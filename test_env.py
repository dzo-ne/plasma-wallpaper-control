"""
Import this first in every test: points HOME and the XDG directories at a temporary folder, so tests can never
read or change the settings, caches or Dolphin menu of the person running them.
"""

import atexit
import os
import shutil
import tempfile

TEST_HOME = tempfile.mkdtemp(prefix="wallpaper-control-test-")
atexit.register(shutil.rmtree, TEST_HOME, ignore_errors=True)

os.environ["HOME"] = TEST_HOME
for _name, _folder in (("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache"),
                       ("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state")):
    os.environ[_name] = os.path.join(TEST_HOME, _folder)
    os.makedirs(os.environ[_name])
