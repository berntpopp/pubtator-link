"""Background queue for review-scoped full-text preparation."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pubtator_link.config import ReviewReragConfig
from pubtator_link.models.review_rerag import PreparationEnqueueResult
from pubtator_link.repositories.review_rerag import ReviewReragRepository
from pubtator_link.services.full_text_preparation import FullTextPreparationService

_MARK_FAILED_ATTEMPTS = 5


class ReviewPreparationQueue:
    """Coordinate in-memory background preparation for review sources."""

    def __init__(
        self,
        config: ReviewReragConfig,
        repository: ReviewReragRepository,
        preparation: FullTextPreparationService,
        logger: Any | None = None,
    ) -> None:
        self.config = config
        self.repository = repository
        self.preparation = preparation
        self.logger = logger or logging.getLogger(__name__)
        self._queue: asyncio.Queue[tuple[str, str, str, str]] = asyncio.Queue()
        self._queued: set[tuple[str, str]] = set()
        self._queued_lock = asyncio.Lock()
        self._workers: list[asyncio.Task[None]] = []
        self._enqueue_tasks: set[asyncio.Task[PreparationEnqueueResult]] = set()
        self._claim_retry_delay_seconds = 1.0

    async def start(self) -> None:
        """Repair abandoned jobs and start background workers."""
        if self._workers:
            return

        await self.repair_startup_jobs()
        for index in range(self.config.prep_concurrency):
            self._workers.append(
                asyncio.create_task(
                    self._worker(),
                    name=f"review-preparation-worker-{index}",
                )
            )
        try:
            await self._reload_queued_jobs()
        except Exception:
            await self.stop()
            raise

    async def stop(self) -> None:
        """Finish pending enqueues, then cancel all background workers."""
        await asyncio.gather(*self._enqueue_tasks, return_exceptions=True)
        for worker in self._workers:
            worker.cancel()

        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def repair_startup_jobs(self) -> int:
        """Mark jobs left running by a previous process as failed."""
        return await self.repository.mark_running_jobs_failed_on_startup()

    async def _reload_queued_jobs(self) -> int:
        """Restore durable queued jobs into the in-memory worker queue."""
        reloaded = 0
        jobs = await self.repository.list_preparation_jobs_by_status("queued")
        for review_id, source_id, source_kind in jobs:
            source_value = _source_value_from_job(source_id=source_id, source_kind=source_kind)
            if source_value is None:
                self.logger.warning(
                    "Queued review preparation job skipped during startup reload",
                    extra={
                        "review_id": review_id,
                        "source_id": source_id,
                        "source_kind": source_kind,
                    },
                )
                continue

            key = (review_id, source_id)
            async with self._queued_lock:
                if key in self._queued:
                    continue
                self._queued.add(key)
            await self._queue.put((review_id, source_id, source_kind, source_value))
            reloaded += 1
        return reloaded

    async def enqueue_pmid(self, review_id: str, pmid: str) -> PreparationEnqueueResult:
        """Queue preparation for a PubTator PMID source."""
        return await self._enqueue(
            review_id=review_id,
            source_id=f"PMID:{pmid}",
            source_kind="pubtator_full_bioc",
            source_value=pmid,
        )

    async def enqueue_curated_url(self, review_id: str, url: str) -> PreparationEnqueueResult:
        """Queue preparation for a curated PDF URL source."""
        return await self._enqueue(
            review_id=review_id,
            source_id=f"URL:{url}",
            source_kind="curated_pdf",
            source_value=url,
        )

    async def _enqueue(
        self,
        *,
        review_id: str,
        source_id: str,
        source_kind: str,
        source_value: str,
    ) -> PreparationEnqueueResult:
        key = (review_id, source_id)
        async with self._queued_lock:
            if key in self._queued:
                return "already_queued"
            self._queued.add(key)

        # Shielded: a client disconnect between the durable insert and the in-memory put
        # would otherwise strand the job as "queued" until the next restart.
        task = asyncio.create_task(
            self._persist_and_queue(review_id, source_id, source_kind, source_value)
        )
        self._enqueue_tasks.add(task)
        task.add_done_callback(self._enqueue_tasks.discard)
        return await asyncio.shield(task)

    async def _persist_and_queue(
        self, review_id: str, source_id: str, source_kind: str, source_value: str
    ) -> PreparationEnqueueResult:
        key = (review_id, source_id)
        try:
            result = await self.repository.enqueue_preparation_job(
                review_id, source_id, source_kind
            )
            if result in {"newly_queued", "previously_failed_requeued"}:
                await self._queue.put((review_id, source_id, source_kind, source_value))
            else:
                self._queued.discard(key)
            return result
        except BaseException:
            self._queued.discard(key)
            raise

    async def _worker(self) -> None:
        while True:
            review_id, source_id, source_kind, source_value = await self._queue.get()
            claimed = False
            requeued = False
            try:
                self.logger.info(
                    "Review preparation job started",
                    extra={
                        "review_id": review_id,
                        "source_id": source_id,
                        "source_kind": source_kind,
                        "timeout_seconds": self.config.document_timeout_seconds,
                    },
                )
                claimed = await self.repository.claim_preparation_job(
                    review_id=review_id, source_id=source_id
                )
                if not claimed:
                    self.logger.info(
                        "Review preparation job skipped because it was not claimable",
                        extra={
                            "review_id": review_id,
                            "source_id": source_id,
                            "source_kind": source_kind,
                        },
                    )
                    continue

                if source_kind == "pubtator_full_bioc":
                    result = await asyncio.wait_for(
                        self.preparation.prepare_pmid(review_id, source_value),
                        timeout=self.config.document_timeout_seconds,
                    )
                elif source_kind == "curated_pdf":
                    result = await asyncio.wait_for(
                        self.preparation.prepare_curated_url(review_id, source_value),
                        timeout=self.config.document_timeout_seconds,
                    )
                else:
                    self.logger.warning(
                        "Unknown review preparation source kind",
                        extra={
                            "review_id": review_id,
                            "source_id": source_id,
                            "source_kind": source_kind,
                        },
                    )
                    result = "failed"
                await self.repository.mark_job_finished(
                    review_id=review_id,
                    source_id=source_id,
                    status=result,
                    error=None,
                )
                self.logger.info(
                    "Review preparation job finished",
                    extra={
                        "review_id": review_id,
                        "source_id": source_id,
                        "source_kind": source_kind,
                        "status": result,
                    },
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                requeued = await self._handle_job_error(
                    exc,
                    claimed=claimed,
                    review_id=review_id,
                    source_id=source_id,
                    source_kind=source_kind,
                    source_value=source_value,
                )
            finally:
                if not requeued:
                    async with self._queued_lock:
                        self._queued.discard((review_id, source_id))
                self._queue.task_done()

    async def _handle_job_error(
        self,
        exc: Exception,
        *,
        claimed: bool,
        review_id: str,
        source_id: str,
        source_kind: str,
        source_value: str,
    ) -> bool:
        """Record a failed job; return whether it was requeued. Never raises ``Exception``."""
        job = {"review_id": review_id, "source_id": source_id, "source_kind": source_kind}
        # Log stable fields + the exception TYPE only. ``logger.exception``
        # would render the message + traceback, which can carry a
        # caller-influenced upstream body or PII.
        if not claimed:
            # Includes a pool-acquire TimeoutError: the row is still "queued", so dropping
            # it here would leave a job that every later enqueue calls "already_queued".
            self.logger.error(
                "Review preparation job failed", extra={**job, "error_type": type(exc).__name__}
            )
            await self._requeue_after_claim_error(
                review_id=review_id,
                source_id=source_id,
                source_kind=source_kind,
                source_value=source_value,
            )
            return True

        if isinstance(exc, TimeoutError):
            error = f"Preparation timed out after {self.config.document_timeout_seconds} seconds"
            self.logger.warning(error, extra=job)
            try:
                await self.repository.record_retrieval_attempt(
                    review_id, source_id, source_kind, "failed", reason=error
                )
            except Exception as record_exc:
                self.logger.warning(
                    "Review preparation attempt not recorded",
                    extra={**job, "error_type": type(record_exc).__name__},
                )
        else:
            error = _error_message(exc)
            self.logger.error(
                "Review preparation job failed", extra={**job, "error_type": type(exc).__name__}
            )
        await self._mark_failed(review_id=review_id, source_id=source_id, error=error)
        return False

    async def _mark_failed(self, *, review_id: str, source_id: str, error: str) -> None:
        """Persist the failure, riding out a short database outage.

        An exception here must not escape: it would end the worker task for good.
        """
        for attempt in range(_MARK_FAILED_ATTEMPTS):
            if attempt:
                await asyncio.sleep(self._claim_retry_delay_seconds * attempt)
            try:
                await self.repository.mark_job_finished(
                    review_id=review_id, source_id=source_id, status="failed", error=error
                )
                return
            except Exception as exc:
                self.logger.error(
                    "Review preparation job status not persisted",
                    extra={
                        "review_id": review_id,
                        "source_id": source_id,
                        "error_type": type(exc).__name__,
                    },
                )

    async def _requeue_after_claim_error(
        self,
        *,
        review_id: str,
        source_id: str,
        source_kind: str,
        source_value: str,
    ) -> None:
        self.logger.warning(
            "Review preparation job claim failed before work started; requeueing",
            extra={
                "review_id": review_id,
                "source_id": source_id,
                "source_kind": source_kind,
                "retry_delay_seconds": self._claim_retry_delay_seconds,
            },
        )
        if self._claim_retry_delay_seconds > 0:
            await asyncio.sleep(self._claim_retry_delay_seconds)
        await self._queue.put((review_id, source_id, source_kind, source_value))


def _error_message(exc: Exception) -> str:
    # Fixed classification only -- never serialize the exception prose (it can
    # carry a caller-influenced upstream body / PII). The source identity travels
    # in the structured source_id / source_kind fields of the job record.
    return "Source preparation failed."


def _source_value_from_job(*, source_id: str, source_kind: str) -> str | None:
    if source_kind == "pubtator_full_bioc" and source_id.startswith("PMID:"):
        return source_id.removeprefix("PMID:") or None
    if source_kind == "curated_pdf" and source_id.startswith("URL:"):
        return source_id.removeprefix("URL:") or None
    return None
