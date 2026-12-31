# Arranging the live map

Choose **Mine** (1) for your own positions, **Tidy** (2) for rows based on
the order of cards in Mine, or **Flow** (3) to follow connections across
the map from left to right. The headings group cards by zone and show their
current health. Switching views keeps the same live cards and events.

Unlock the map to drag a card by its header. Moves are stored on the server
for the selected view. Use **Arrange anew** to rebuild Tidy from the current
Mine positions or Flow from the current connections. Each action affects
only the open view. A shared link with `?view=flow` selects Flow on entry.

The add-on stores Mine and the lock state in `runtime/jamflow/layout.json`.
Generated layouts live alongside it in `layout-tidy.json` and
`layout-flow.json`. New helpers fill free slots under the existing heading
without moving other cards. Removing a helper rebuilds both views and
preserves manual moves for the remaining cards. The lock also protects
Mine from a save sent by a tab that still thinks the map is unlocked.
