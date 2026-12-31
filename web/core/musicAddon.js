/**
 * musicAddon.js: what the app takes from the music add-on, or quiet stand-ins when the add-on is off or not installed.
 *
 * A plain `import ... from '../plugins/...'` in the app stops the WHOLE page when that one file is missing: the
 * page stays blank. The app never imports an add-on that way; it asks here and starts either way.
 */
const folder = '../../plugins/music/web/';
const take = (file) => import(folder + file).catch(() => null);

const [drag, songs, radio, jobs] = await Promise.all(
    ['music-panel-drag.js', 'SongManager.js', 'airadio-bridge.js', 'songJobs.js'].map(take));

// The same calls as the add-on's SongJobs, with no songs in it.
class NoSongJobs {
    jobs = new Map();
    follow() {}
    onFrame() {}
    connected() {}
    sync() {}
    shown() {}
    notice() {}
}

export const enableMusicPanelDrag = drag?.enableMusicPanelDrag ?? (() => {});
export const createSongManager = songs?.createSongManager ?? (() => null);
export const connectAiradio = radio?.connectAiradio ?? (() => {});
export const SongJobs = jobs?.SongJobs ?? NoSongJobs;
