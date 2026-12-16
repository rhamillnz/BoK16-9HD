// The dev server for recording the film: the same as vite.config.ts, but it ignores file changes, so an edit
// made while a film renders cannot reload the page under the recorder.
import { mergeConfig } from 'vite';
import base from '../../vite.config';

export default mergeConfig(base, { server: { hmr: false, watch: null } });
