# Drive bulk converter

The existing release ZIP workflow is unchanged. The new workflow supports one input tree, mixed pilots, bulk processing and optional checkpoint reuse. Pages and photos use the existing engine and settings. There is no WordPress integration.

## Browser route

Open PDF_Bulk.ipynb in a fresh Google Colab session. It expects My Drive/Qwikchute PDFs with the folder names in drive_bulk.py. The notebook mounts Drive with account-wide access to the runtime. It downloads fixed, hash-checked source files from this public repository. PDFs and reports stay off GitHub. Run pilot, inspect results and confirm the device checks before bulk. The notebook is pinned to a specific revision. Repin its source and hashes when updating the engine.

## Optional GitHub Actions route

The workflow is manual and restricted to main. Review and merge this branch before using Actions. Use a dedicated Google account with storage, access to only the project folder as editor, and no unrelated data. Files uploaded to My Drive by that account can consume its quota and be owned by it. Folder configuration limits where the program operates, not the powers of an OAuth token.

1. On a trusted computer use rclone config to create a Google Drive remote named pdfdrive. Authorize the dedicated account with read/write Drive access. Set root_folder_id to the ID of the project folder. Verify with rclone lsd pdfdrive: and confirm the numbered folders appear. See https://rclone.org/drive/ .
2. Add only that remote's unencrypted configuration section, including [pdfdrive], to the Actions repository secret PDF_RCLONE_CONFIG. Never put it in source, chat, reports or logs. Restrict write access to the repository and review workflow changes before merging. Revoke the grant when retired.
3. Choose Actions → Drive PDF conversion → Run workflow on main. Start with pilot. Inspect the pilot PDFs and summary.csv on Android, iPhone and desktop. Confirm arrows, selectable text, warranty and returns. For bulk enter the pilot folder name in reviewed and confirm the checks. Use the same execution environment for both runs.
4. Check 05 - Reports for the final summary. Use only matching PASS files from 03 - Website Ready. REVIEW may include an unconverted copy. Inspect ERROR entries even if the PDF exists. The runner stops after 350 minutes. For reuse enter bulk-.../checkpoint-20 or bulk-.../summary without extension in resume. Each run creates fresh output folders. Reuse checks both source and output hashes and still requires downloads. Keep reports and output folders trusted and unchanged.

Run python -m unittest discover locally. Local tests cover mounted folders, not OAuth or hosted runners. No credentials, Drive IDs or production documents belong in this repository.
