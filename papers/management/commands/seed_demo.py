import secrets
from datetime import date

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand

from accounts.models import ExpertiseProfile
from papers.models import Paper, PaperMeta
from reading.service import add_to_queue

DEMO_PAPERS = [
    PaperMeta("1706.03762", "Attention Is All You Need", ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"], "The Transformer, a model based solely on attention.", "https://arxiv.org/pdf/1706.03762", date(2017, 6, 12), ["cs.CL", "cs.LG"]),
    PaperMeta("1512.03385", "Deep Residual Learning for Image Recognition", ["Kaiming He", "Xiangyu Zhang", "Shaoqing Ren", "Jian Sun"], "Residual networks ease the training of very deep networks.", "https://arxiv.org/pdf/1512.03385", date(2015, 12, 10), ["cs.CV"]),
    PaperMeta("2010.11929", "An Image is Worth 16x16 Words: Transformers for Image Recognition at Scale", ["Alexey Dosovitskiy", "Lucas Beyer", "Alexander Kolesnikov"], "A pure transformer applied to image patches performs well on image classification.", "https://arxiv.org/pdf/2010.11929", date(2020, 10, 22), ["cs.CV", "cs.LG"]),
    PaperMeta("2106.09685", "LoRA: Low-Rank Adaptation of Large Language Models", ["Edward J. Hu", "Yelong Shen", "Phillip Wallis"], "Freeze the pretrained weights and train low-rank update matrices.", "https://arxiv.org/pdf/2106.09685", date(2021, 6, 17), ["cs.CL", "cs.LG"]),
    PaperMeta("2006.11239", "Denoising Diffusion Probabilistic Models", ["Jonathan Ho", "Ajay Jain", "Pieter Abbeel"], "High quality image synthesis with diffusion probabilistic models.", "https://arxiv.org/pdf/2006.11239", date(2020, 6, 19), ["cs.LG", "stat.ML"]),
]


class Command(BaseCommand):
    help = "Create a demo reader with five ML papers queued. --now builds cards here; --videos also renders Detailed videos."

    def add_arguments(self, parser):
        parser.add_argument("--now", action="store_true", help="Build the cards in this process instead of the worker")
        parser.add_argument("--videos", action="store_true", help="Also render the Detailed video for each paper (slow)")

    def handle(self, *args, now=False, videos=False, **options):
        user, created = User.objects.get_or_create(username="demo")
        if created:
            password = secrets.token_urlsafe(9)
            user.set_password(password)
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Demo login: demo / password: {password}  (shown once)"))
        else:
            self.stdout.write("Demo user already exists; password unchanged.")
        profile, _ = ExpertiseProfile.objects.get_or_create(user=user)
        profile.interests = [{"field": "computer vision", "level": "intermediate"}, {"field": "llms", "level": "beginner"}]
        profile.save()

        for meta in DEMO_PAPERS:
            add_to_queue(user, meta)
        call_command("fetch_feed", stdout=self.stdout)

        if now or videos:
            from cards.build import build_card

            for meta in DEMO_PAPERS:
                paper = Paper.objects.get(arxiv_id=meta.arxiv_id)
                if paper.card_status != "ready":
                    self.stdout.write(f"Building card for {meta.arxiv_id}…")
                    build_card(paper.pk)
        if videos:
            from videos.models import VideoJob
            from videos.tasks import run_video_job

            for meta in DEMO_PAPERS:
                paper = Paper.objects.get(arxiv_id=meta.arxiv_id)
                if paper.card_status == "ready" and not paper.videos.filter(mode="high_level").exists():
                    self.stdout.write(f"Rendering Detailed video for {meta.arxiv_id}…")
                    job, _ = VideoJob.objects.get_or_create(paper=paper, mode="high_level", state="queued")
                    run_video_job(job.pk)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
