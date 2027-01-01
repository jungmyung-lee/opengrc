import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ai.client import AIConfigurationError, GroqClient
from ai.embeddings import FastEmbedEmbedder
from ai.enums import AIFeature
from ai.eval.scorer import FEATURE_ORDER, evaluate, update_scores_md

DEFAULT_SCORES_PATH = Path(__file__).resolve().parents[2] / "SCORES.md"


class Command(BaseCommand):
    help = "Score AI features locally against their test sets. Never run this in CI."

    def add_arguments(self, parser):
        parser.add_argument(
            "--feature",
            choices=["all", *FEATURE_ORDER],
            default="all",
        )
        parser.add_argument("--case", dest="only_case", default=None)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--update-scores", action="store_true")
        parser.add_argument("--scores-path", default=None)
        parser.add_argument("--verbose", action="store_true")

    def handle(self, *args, **options):
        feature_arg = options["feature"]
        features = list(FEATURE_ORDER) if feature_arg == "all" else [feature_arg]
        client = None
        embedder = None
        if any(feature != AIFeature.SIMILAR_PAST_ISSUES.value for feature in features):
            try:
                client = GroqClient()
            except AIConfigurationError as exc:
                raise CommandError(str(exc)) from exc
        if AIFeature.SIMILAR_PAST_ISSUES.value in features:
            embedder = FastEmbedEmbedder()
        scores = evaluate(
            features,
            client=client,
            embedder=embedder,
            only_case=options["only_case"],
        )
        for score in scores:
            status = "PASS" if score.passed else "FAIL"
            self.stdout.write(f"{score.feature}: {status} - {score.summary} [model: {score.model}]")
            if options["verbose"]:
                self.stdout.write(json.dumps(score.metrics, indent=2, sort_keys=True))
        if options["update_scores"]:
            path = Path(options["scores_path"]) if options["scores_path"] else DEFAULT_SCORES_PATH
            update_scores_md(scores, path, seed=options["seed"])
            self.stdout.write(f"Updated {path}")
