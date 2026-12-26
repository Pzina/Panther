import os
import sys
import tempfile
from pathlib import Path

os.environ["PANTHER_CLIP_DATA"] = tempfile.mkdtemp()  # jamais les vrais projets de l'utilisateur
sys.path.insert(0, str(Path(__file__).parent.parent))
