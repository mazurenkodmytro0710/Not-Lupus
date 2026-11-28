# Frozen Not Lupus engine (before the single holdout run)

Frozen: 2026-11-28 16:52    , commit 1c245aa, engine layers C+T (DEFAULT_LAYERS).
All tuning so far used dev-30 only. Hashes are of the git blobs (LF line endings):

```
cfecad92cbaca20b1eb61a181d9ee9d6e000cde5754bdf6037758bda90105e0c  src/engine/rank.py
1984d4bce7332787dd66ed0354b8ea653051477404eb9010a914f9833b244d88  src/engine/investigate.py
0318aa40b89351f1eb9a59404edb1af2b6378f2eab922bf3cb8dbbc32fc9e084  src/engine/fault_type.py
e86ec0213c21ca421e6fffd9bc6403656d8cac4ca07a6ad0ce88fd4d76d1f564  src/engine/traces.py
8a64e7288e9efd701b0623f7152a69ceace8f5ebacf19623bb52232a89f592bc  src/engine/onset.py
296fa7749f8169f2b3caff415d94e1e2d2730246b1d20e9600cb19995634cf7a  src/engine/features.py
c4fcea00e00854fc9be9737d5c91152e3611789f529a20902d0c7741a59ff41a  src/scoring.py
68265d7777360a7fa9c564706ebb744b574ca0dc0a7c3789113c4b82254c9116  src/evidence.py
b1f0ad7ca2d9421dab8b1b9cec776ece5d20fb98d628399c17fe81e04e41ce6c  src/candidates.py
```

Verify: `for f in <files>; do git show HEAD:$f | sha256sum; done` (working-tree hashes differ on Windows because of CRLF).
No ranking logic, threshold or layer flag may change after the holdout run while this file is in force.
