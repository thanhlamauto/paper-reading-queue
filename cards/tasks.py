from django_q.tasks import async_task


def enqueue_card(paper_id: int) -> None:
    """Build the paper card in the background worker."""
    async_task("cards.build.build_card", paper_id, task_name=f"card-{paper_id}")
