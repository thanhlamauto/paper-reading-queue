from django_q.tasks import async_task


def enqueue_card(paper_id: int) -> None:
    """Build the paper card in the background worker."""
    async_task("cards.build.build_card", paper_id, task_name=f"card-{paper_id}")


def enqueue_answer(question_id: int) -> None:
    """Answer a reader's question in the background worker, so the web process never waits on the model."""
    async_task("cards.answer.answer_question", question_id, task_name=f"answer-{question_id}")
