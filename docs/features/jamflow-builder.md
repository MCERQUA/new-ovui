# JamFlow Builder

Open **JamFlow → Builder** and choose a saved workflow. Use the selector beside **Run log** to inspect a recent execution by start time, status and run ID. Changing the selection updates the log and **Step output** without running anything. Click a matching block to see its recorded result in the inspector. If the workflow has changed, the drawer still includes steps from the earlier version.

## Import a diagram

Save any edits first. Choose **Import picture** and select a still PNG, JPEG or WebP diagram. The size limits are 8 MiB and 16 megapixels. Confirm only if the diagram can be sent to the vision provider configured for this installation. Builder sends a resized copy without the original file metadata.

The result opens as a new saved workflow. Builder skips invalid connections and shows how many it skipped. Review the labels and connections against the original. Select a dashed placeholder and choose **Replace placeholder** to assign a supported block. This includes helpers, which a picture cannot activate. Schedules start paused. Verify the interval before enabling a schedule and saving.

If vision is unavailable or no usable blocks are found, the current workflow stays open. Check the vision settings or try a clearer diagram.
