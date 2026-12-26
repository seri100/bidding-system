# Separate application and bid deadlines

The official list's application deadline column is stored as `참가신청마감일시`. The separate `입찰마감일시` remains empty until the official detail supplies a bid deadline. This prevents a list-only result from being treated as an expired bid when the earlier application deadline passes.

An exact posted-date query and detail check confirmed that the two fields can differ for the same notice. Both archived cases retained the actual bid deadline after normalization. The validation continues to run in read-only mode.
