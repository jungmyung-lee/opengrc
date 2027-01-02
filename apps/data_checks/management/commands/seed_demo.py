"""``python manage.py seed_demo --seed 42``: rebuild the synthetic demo organizations."""

import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.data_checks.demo_data import DEFAULT_SEED
from apps.data_checks.seed import SeedError, seed_demo
from apps.data_checks.seed_data import DEFAULT_PASSWORD, ORGANIZATIONS

PASSWORD_ENV = "SEED_DEMO_PASSWORD"


class Command(BaseCommand):
    help = (
        "Rebuild Kestrel Supply Co. and Northstar Components from scratch with synthetic data: "
        "people, project types, projects, uploaded CSV files and check results with planted "
        "problems. The same --seed always gives the same content, and running it twice does not "
        "double anything. Only the two demo organizations and the demo users are touched."
    )

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="default: 42")
        parser.add_argument(
            "--skip-embeddings",
            action="store_true",
            help="do not compute embeddings (CI uses this; nothing needs them yet)",
        )
        parser.add_argument(
            "--password",
            help=f"password of every demo user (default: ${PASSWORD_ENV} or '{DEFAULT_PASSWORD}')",
        )
        parser.add_argument(
            "--answer-key-dir",
            help=(
                "where the scorer's answer key is written. Default: ai/eval/answer_keys, but only "
                f"for seed {DEFAULT_SEED}, the seed the committed key belongs to"
            ),
        )
        parser.add_argument(
            "--no-answer-key", action="store_true", help="do not write the answer key"
        )
        parser.add_argument(
            "--export-csv-dir",
            help="also write the demo CSV files here, ready to upload by hand (<dir>/<org>/*.csv)",
        )

    def handle(self, *args, **options):
        if options["seed"] < 0:
            raise CommandError("--seed must be zero or a positive whole number.")
        password = options["password"] or os.environ.get(PASSWORD_ENV) or DEFAULT_PASSWORD

        answer_key_dir = self._answer_key_dir(options)
        try:
            result = seed_demo(
                seed=options["seed"],
                password=password,
                answer_key_dir=answer_key_dir,
                export_csv_dir=(
                    Path(options["export_csv_dir"]) if options["export_csv_dir"] else None
                ),
            )
        except SeedError as error:
            raise CommandError(str(error)) from error

        out = self.stdout.write
        out(self.style.SUCCESS(f"Demo data rebuilt with seed {result.seed}."))
        for key, value in result.counts.items():
            out(f"  {key}: {value}")
        if result.answer_key_written:
            out(f"  answer key: written to {answer_key_dir}")
        elif answer_key_dir is None and not options["no_answer_key"]:
            out(f"  answer key: not written (the committed key is for seed {DEFAULT_SEED})")
        if result.exported_to:
            out(f"  demo CSV files: {result.exported_to}")
        if options["skip_embeddings"]:
            out("  embeddings: skipped")
        out("Log in with these synthetic users (same password for all):")
        for spec in ORGANIZATIONS:
            names = [spec.admin] + [m.username for m in spec.members]
            out(f"  {spec.name}: " + ", ".join(names))
        shown = (
            "the one you passed"
            if options["password"]
            else (f"${PASSWORD_ENV}" if os.environ.get(PASSWORD_ENV) else f"'{DEFAULT_PASSWORD}'")
        )
        out(f"  password: {shown}")

    def _answer_key_dir(self, options) -> Path | None:
        """Where to write the answer key, or ``None`` for nowhere.

        The committed key in ``ai/eval/answer_keys`` belongs to seed 42, so another seed never
        overwrites it unless ``--answer-key-dir`` says where to write.
        """
        if options["no_answer_key"]:
            return None
        if options["answer_key_dir"]:
            return Path(options["answer_key_dir"])
        if options["seed"] == DEFAULT_SEED:
            return Path(settings.BASE_DIR) / "ai" / "eval" / "answer_keys"
        return None
