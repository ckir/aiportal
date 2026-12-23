import pytest

from aiportal.roster import load_roster
from aiportal.settings import load_settings


@pytest.fixture
def roster():
    return load_roster(load_settings({}).roster_file)
