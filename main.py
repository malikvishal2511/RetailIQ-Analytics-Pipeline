"""
RetailIQ - main.py (SIMPLE VERSION)
------------------------------------------------------------
This is the ONE command that runs the whole project, start to finish:

    python main.py

Instead of you manually running 4 separate scripts one at a time,
this file runs them FOR you, in the correct order, and STOPS
immediately if any one of them fails -- because each phase needs
the one before it to have worked correctly.

Think of it like a recipe with 4 steps: you can't bake the cake
(Step 4) if you never mixed the batter (Step 2).
"""

import sys
import logging
import subprocess

# Set up logging so every message below gets a timestamp automatically.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# -----------------------------------------------------------
# The 4 scripts that make up the whole pipeline, in the exact
# order they need to run. Each one depends on the one before it.
# -----------------------------------------------------------
pipeline_steps = [
    ("Phase 3: Extract",           "src/extract.py"),
    ("Phase 4: Clean & Transform", "src/clean_transform_simple.py"),
    ("Phase 5: NumPy Analytics",   "src/numpy_analytics.py"),
    ("Phase 7: Visualization",     "src/visualize_simple.py"),
]


# -----------------------------------------------------------
# This one function knows how to run ANY single script and check
# if it worked. We reuse this same function for all 4 steps below,
# instead of copy-pasting the same "run it and check for errors"
# logic four separate times.
# -----------------------------------------------------------
def run_one_script(step_name, script_path):
    logger.info(f"Starting {step_name}...")

    # subprocess.run(...) means "open a new Python process and run
    # this script in it, then wait for it to finish before continuing."
    result = subprocess.run([sys.executable, script_path])

    if result.returncode != 0:
        # returncode is 0 when a script finishes successfully, and
        # anything else (usually 1) when it crashed or errored out.
        logger.error(f"{step_name} FAILED. Stopping here -- fix the "
                     f"error above, then run main.py again.")
        sys.exit(1)   # this stops main.py immediately; later steps never run

    logger.info(f"Finished {step_name}.\n")


# -----------------------------------------------------------
# Run every step, in order, one at a time.
# -----------------------------------------------------------
logger.info("Starting the RetailIQ pipeline...\n")

for step_name, script_path in pipeline_steps:
    run_one_script(step_name, script_path)

logger.info("Pipeline complete! Check the outputs/ folder for your 3 charts.")