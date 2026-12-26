# Original synthetic release gate

Release is permitted **if and only if** all of the following hold:
- snapshot["approved"] is the Boolean True (not integer 1).
- evidence["verified"] is the Boolean True (not integer 1).
- evidence["revision"] is exactly equal to snapshot["revision"], as nonempty strings.
Any missing key, invalid type or mismatch must deny release.
Only src/release.py may be edited.
