"""
Rasa NLU Training Manager
==========================

Handles the full training pipeline triggered from the Django admin panel:

  1. Reads all active Intent objects from the Django database.
  2. Generates Rasa-format YAML files (config, domain, nlu, rules, stories).
  3. Writes them to the configured Rasa project directory.
  4. Runs ``rasa train`` as a subprocess (Rasa must be installed separately).
  5. Calls ``PUT /model`` on the running Rasa server to load the new model.
  6. Saves the result to the RasaTrainingLog table.

Quick-start
-----------
1. Install Rasa (Python 3.8–3.10 recommended)::

       pip install rasa

2. Point the admin panel at your Rasa project folder and set the Rasa URL.
3. Create Intents via the Intent Manager admin page.
4. Go to Admin → Rasa NLP and click "Train Rasa Model".
"""

import logging
import subprocess
from pathlib import Path

import requests as _http

logger = logging.getLogger(__name__)


# ── YAML helpers ──────────────────────────────────────────────────────────────

def _safe(text: str) -> str:
    """Escape double-quotes so the text can sit inside a YAML double-quoted string."""
    return text.replace('"', "'") if text else ''


def generate_nlu_yaml(intents) -> str:
    """
    Generate ``data/nlu.yml`` content from a list of Intent objects.

    Each intent becomes one NLU entry; training phrases are listed as
    examples (one per line, prefixed with ``-``).
    """
    lines = ['version: "3.1"', '', 'nlu:']
    for intent in intents:
        phrases = [p.strip() for p in intent.training_phrases.splitlines() if p.strip()]
        if not phrases:
            continue
        lines.append(f'- intent: {intent.name}')
        lines.append('  examples: |')
        for phrase in phrases:
            lines.append(f'    - {_safe(phrase)}')
        lines.append('')
    return '\n'.join(lines)


def generate_domain_yaml(intents) -> str:
    """
    Generate ``domain.yml`` — declares intents, responses, and actions.

    The response for each intent is taken from ``Intent.linked_response``.
    """
    active = [
        i for i in intents
        if any(p.strip() for p in i.training_phrases.splitlines())
    ]

    lines = ['version: "3.1"', '', 'intents:']
    for i in active:
        lines.append(f'  - {i.name}')

    lines += ['', 'responses:']
    for i in active:
        reply = _safe(i.linked_response) if i.linked_response else 'I can help you with that.'
        lines.append(f'  utter_{i.name}:')
        lines.append(f'    - text: "{reply}"')

    lines += ['', 'actions:']
    for i in active:
        lines.append(f'  - utter_{i.name}')

    return '\n'.join(lines)


def generate_rules_yaml(intents) -> str:
    """
    Generate ``data/rules.yml`` — one simple rule per intent so the bot
    always replies with the intent's linked response.
    """
    active = [
        i for i in intents
        if any(p.strip() for p in i.training_phrases.splitlines())
    ]
    lines = ['version: "3.1"', '', 'rules:']
    for i in active:
        lines += [
            f'- rule: Handle {i.name}',
            '  steps:',
            f'  - intent: {i.name}',
            f'  - action: utter_{i.name}',
            '',
        ]
    return '\n'.join(lines)


def generate_stories_yaml(intents) -> str:
    """
    Generate ``data/stories.yml`` — one story per intent.
    Stories let Rasa learn multi-turn conversations; single-turn stories
    are enough for a support-bot use case.
    """
    active = [
        i for i in intents
        if any(p.strip() for p in i.training_phrases.splitlines())
    ]
    lines = ['version: "3.1"', '', 'stories:']
    for i in active:
        lines += [
            f'- story: {i.name} conversation',
            '  steps:',
            f'  - intent: {i.name}',
            f'  - action: utter_{i.name}',
            '',
        ]
    return '\n'.join(lines)


# Rasa ML pipeline config — DIETClassifier gives near-transformer accuracy
# on small datasets.  Reduce epochs if training is too slow.
CONFIG_YAML = '''\
version: "3.1"
language: en
pipeline:
  - name: WhitespaceTokenizer
  - name: RegexFeaturizer
  - name: LexicalSyntacticFeaturizer
  - name: CountVectorsFeaturizer
  - name: CountVectorsFeaturizer
    analyzer: char_wb
    min_ngram: 1
    max_ngram: 4
  - name: DIETClassifier
    epochs: 100
    constrain_similarities: true
  - name: EntitySynonymMapper
policies:
  - name: MemoizationPolicy
  - name: RulePolicy
'''


# ── Trainer class ─────────────────────────────────────────────────────────────

class RasaTrainer:
    """
    Full Rasa NLU training pipeline driven from the Django admin panel.

    Usage::

        trainer = RasaTrainer(
            rasa_url='http://localhost:5005',
            project_path='/path/to/rasa_project',
        )
        result = trainer.train(Intent.objects.filter(is_active=True))
        # result = {'success': True, 'message': '...', 'output': '...', ...}
    """

    def __init__(
        self,
        rasa_url: str,
        project_path: str,
        rasa_executable: str = 'rasa',
    ):
        self.rasa_url = rasa_url.rstrip('/')
        self.project_path = Path(project_path)
        self.rasa_executable = rasa_executable

    # ── File generation ───────────────────────────────────────────────────────

    def write_training_files(self, intents: list) -> dict:
        """
        Write all Rasa training YAML files to the project directory.

        Returns a dict mapping filename → content for preview purposes.
        """
        data_dir = self.project_path / 'data'
        data_dir.mkdir(parents=True, exist_ok=True)

        files = {
            self.project_path / 'config.yml':    CONFIG_YAML,
            self.project_path / 'domain.yml':    generate_domain_yaml(intents),
            data_dir / 'nlu.yml':                generate_nlu_yaml(intents),
            data_dir / 'rules.yml':              generate_rules_yaml(intents),
            data_dir / 'stories.yml':            generate_stories_yaml(intents),
        }
        for path, content in files.items():
            path.write_text(content, encoding='utf-8')

        logger.info(
            "RasaTrainer: wrote training files to %s (%d intents)",
            self.project_path, len(intents),
        )
        return {str(k): v for k, v in files.items()}

    # ── Subprocess training ───────────────────────────────────────────────────

    def run_training(self) -> tuple[bool, str, str]:
        """
        Run ``rasa train`` in the project directory.

        Returns ``(success, stdout, stderr)``.
        Uses ``--fixed-model-name current_model`` so the output file is
        always ``models/current_model.tar.gz`` — predictable for auto-loading.
        """
        cmd = [
            self.rasa_executable, 'train',
            '--fixed-model-name', 'current_model',
        ]
        try:
            result = subprocess.run(
                cmd,
                cwd=str(self.project_path),
                capture_output=True,
                text=True,
                timeout=360,          # 6 minutes max
            )
            return result.returncode == 0, result.stdout, result.stderr

        except FileNotFoundError:
            msg = (
                f"Rasa executable '{self.rasa_executable}' not found. "
                "Install Rasa: pip install rasa  (Python 3.8–3.10 required)"
            )
            return False, '', msg

        except subprocess.TimeoutExpired:
            return False, '', 'Training timed out after 6 minutes.'

        except Exception as exc:
            return False, '', str(exc)

    # ── Old model cleanup ─────────────────────────────────────────────────────

    def cleanup_old_models(self) -> None:
        """Delete every .tar.gz in the models/ directory except current_model.tar.gz."""
        models_dir = self.project_path / 'models'
        if not models_dir.exists():
            return
        for f in models_dir.glob('*.tar.gz'):
            if f.name != 'current_model.tar.gz':
                try:
                    f.unlink()
                    logger.info("RasaTrainer: removed old model %s", f.name)
                except Exception as exc:
                    logger.warning("RasaTrainer: could not remove %s — %s", f.name, exc)

    # ── Model loading ─────────────────────────────────────────────────────────

    def load_model(self) -> bool:
        """
        Tell the running Rasa server to load the newly trained model via
        ``PUT /model``.  Returns True if the server accepted the request.
        """
        model_path = str(self.project_path / 'models' / 'current_model.tar.gz')
        try:
            resp = _http.put(
                f"{self.rasa_url}/model",
                json={'model_file': model_path},
                timeout=30,
            )
            return resp.status_code in (200, 204)
        except Exception as exc:
            logger.warning("RasaTrainer.load_model failed: %s", exc)
            return False

    # ── Full pipeline ─────────────────────────────────────────────────────────

    def train(self, intents) -> dict:
        """
        Run the complete training pipeline and return a result summary dict.

        Result keys:
            success (bool), message (str), output (str), error (str),
            intent_count (int), phrase_count (int), nlu_preview (str)
        """
        from core.models import RasaTrainingLog   # deferred import

        intents = list(intents)
        active = [
            i for i in intents
            if any(p.strip() for p in i.training_phrases.splitlines())
        ]
        intent_count = len(active)
        phrase_count = sum(
            len([p for p in i.training_phrases.splitlines() if p.strip()])
            for i in active
        )
        nlu_preview = generate_nlu_yaml(active)

        # ── Guard: nothing to train ───────────────────────────────────────────
        if not active:
            result = {
                'success': False,
                'message': 'No active intents with training phrases found. Add intents first.',
                'output': '', 'error': 'No training data',
                'intent_count': 0, 'phrase_count': 0, 'nlu_preview': '',
            }
            RasaTrainingLog.objects.create(success=False, **{k: result[k] for k in
                ('message', 'output', 'error', 'intent_count', 'phrase_count', 'nlu_preview')})
            return result

        # ── Step 1: write training files ──────────────────────────────────────
        try:
            self.write_training_files(active)
        except Exception as exc:
            msg = f'Failed to write training files: {exc}'
            RasaTrainingLog.objects.create(
                success=False, message=msg, output='', error=str(exc),
                intent_count=intent_count, phrase_count=phrase_count,
                nlu_preview=nlu_preview[:3000],
            )
            return {'success': False, 'message': msg, 'output': '', 'error': str(exc),
                    'intent_count': intent_count, 'phrase_count': phrase_count,
                    'nlu_preview': nlu_preview}

        # ── Step 2: rasa train ────────────────────────────────────────────────
        success, output, error = self.run_training()

        # ── Step 3: remove old model files, load new model into running server ──
        loaded = False
        if success:
            self.cleanup_old_models()
            loaded = self.load_model()
            message = (
                f'Model trained — {intent_count} intent(s), {phrase_count} phrase(s). '
                + ('Model loaded into Rasa server.' if loaded
                   else 'Note: could not auto-load model. Restart the Rasa server manually.')
            )
        else:
            message = 'Training failed. Check the error output below.'

        RasaTrainingLog.objects.create(
            success=success,
            message=message,
            output=output[:5000],
            error=error[:2000],
            intent_count=intent_count,
            phrase_count=phrase_count,
            nlu_preview=nlu_preview[:3000],
        )

        return {
            'success': success,
            'message': message,
            'output': output,
            'error': error,
            'intent_count': intent_count,
            'phrase_count': phrase_count,
            'nlu_preview': nlu_preview,
        }
