/**
 * musicAddon.js: what the app takes from the music add-on, or quiet stand-ins when the add-on is off or not installed.
 *
 * A plain `import ... from '../plugins/...'` in the app stops the WHOLE page when that one file is missing: the
 * page stays blank. The app asks here which add-ons are on, and imports the add-on's files only when it is.
 */
// A slow or failed answer must not hold up the page or switch an add-on off: then the page tries the files as before.
const assets = await fetch('/api/plugins/assets', { credentials: 'same-origin', signal: AbortSignal.timeout(4000) })
    .then((response) => (response.ok ? response.json() : null))
    .catch(() => null);
const known = Array.isArray(assets?.web) && Array.isArray(assets?.active);

export const musicOn = !known || assets.web.includes('music');
export const addonOn = (id) => !known || assets.active.includes(id);

const folder = '../../plugins/music/web/';
const take = (file) => import(folder + file).catch(() => null);

const [drag, songs, radio, jobs] = musicOn
    ? await Promise.all(['music-panel-drag.js', 'SongManager.js', 'airadio-bridge.js', 'songJobs.js'].map(take))
    : [];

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
