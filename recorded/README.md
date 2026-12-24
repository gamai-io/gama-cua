# Files kept for the record, not for scoring

`predictions_8b_400.as-recorded.json` is the 8B run behind the 64.5 % (258/400) figure that appears on the model
card. It is here because deleting a result is worse than explaining it.

**It cannot be rescored.** The points are in a normalised coordinate space and the file stores no image dimensions,
so `tools/score.py` will report ~0.75 % and a wall of flag mismatches. That is the file's defect, not a measurement:
with the image sizes the same rows reproduce 258/400.

Do not quote a number produced by scoring this file. `CLAIMS.md` (C7) carries the status, and `docs/RERUN.md` is the
runbook that replaces it with a record that has `coord_space` and `image_size`.
