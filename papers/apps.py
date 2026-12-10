from django.apps import AppConfig


class PapersConfig(AppConfig):
    name = "papers"

    def ready(self):
        from django.db import close_old_connections
        from django_q.signals import post_execute, pre_execute

        # Background tasks don't pass through a web request, so nothing else drops a database connection that
        # Postgres closed while the worker sat idle: check before and after each task.
        pre_execute.connect(lambda sender, **kw: close_old_connections(), weak=False, dispatch_uid="q-db-pre")
        post_execute.connect(lambda sender, **kw: close_old_connections(), weak=False, dispatch_uid="q-db-post")
