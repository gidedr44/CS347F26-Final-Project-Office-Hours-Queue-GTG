import pathlib

from django.urls import path
from . import views

_this_dir = pathlib.Path(__file__).resolve().parent
assert not (_this_dir / "settings.py").exists(), "officeQueue/urls.py should NOT have a sibling named settings.py"
assert (_this_dir / "models.py").exists(), "officeQueue/urls.py should have a sibling named models.py"

urlpatterns = [

]
