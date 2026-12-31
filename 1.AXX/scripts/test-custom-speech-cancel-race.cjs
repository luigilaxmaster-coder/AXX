/** A late PCM poll after barge-in must never play over a newer response. */
const assert = require('node:assert/strict');
const path = require('node:path');
const {requirePlaywright} = require('./test-browser-runtime.cjs');
const {chromium} = requirePlaywright();

(async () => {
    const browser = await chromium.launch({headless:true,
        executablePath:process.env.AXX_TEST_CHROMIUM || path.join(process.env.LOCALAPPDATA,
            'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe'),
        args:['--autoplay-policy=no-user-gesture-required']});
    try {
        const page = await browser.newPage();
        await page.setContent('<html><body>speech cancellation race</body></html>');
        await page.evaluate(() => {
            window.Axx = {nativeVoice:{}, backendRequest:async(method, path) => {
                if (path.endsWith('/start')) return {stream_id:'late-response'};
                return new Promise(resolve => {
                    window.releaseLatePoll = () => resolve({
                        events:[{seq:1, pcm_base64:btoa('\x01\x01'.repeat(2400)), sample_rate:24000, channels:1}],
                        done:true,
                    });
                });
            }};
            window.reader = {chunks:['stale response'], lang:'es-DO', index:0, offset:0, rate:1,
                generation:1, state:'starting', awaitingText:false, nativePending:false,
                onEnded(){window.ended=true;}};
        });
        await page.addScriptTag({path:path.join(__dirname, 'native-speech-stream.js')});
        await page.evaluate(() => {
            window.oldStream = reader.nativeStream = new Axx.CustomSpeechStream(reader, {name:'moss:axx-alba'}, 1);
            window.oldTask = oldStream.play();
        });
        await page.waitForFunction(() => typeof window.releaseLatePoll === 'function');
        await page.evaluate(async () => {
            // This mirrors cancelUtterance: invalidate generation, then stop.
            reader.generation++;
            reader.nativePending = false;
            await oldStream.stop();
            window.pendingAfterStop = reader.nativePending;
        });

        await page.evaluate(() => {
            reader.generation++;
            reader.index = 0;
            reader.chunks = ['new response'];
            reader.state = 'starting';
            window.Axx.backendRequest = async (method, path) => {
                if (path.endsWith('/start')) return {stream_id:'new-response'};
                return {events:[{seq:1, pcm_base64:btoa('\x01\x01'.repeat(4800)), sample_rate:24000, channels:1}], done:true};
            };
            window.newStream = reader.nativeStream = new Axx.CustomSpeechStream(reader, {name:'moss:axx-alba'}, reader.generation);
            window.newTask = newStream.play();
        });
        await page.waitForFunction(() => newStream.played);
        await page.evaluate(() => releaseLatePoll());
        await page.evaluate(() => oldTask);
        await page.waitForFunction(() => window.ended === true);
        const state = await page.evaluate(() => ({
            oldChunks:oldStream.evidence.chunks,
            oldSources:oldStream.sources.size,
            newChunks:newStream.evidence.chunks,
            newEnded:newStream.evidence.ended_event,
            pendingAfterStop,
        }));
        assert.deepEqual(state, {oldChunks:0, oldSources:0, newChunks:1, newEnded:true, pendingAfterStop:false});
        await page.evaluate(() => newTask);
        console.log('PASS: late interrupted PCM ignored, pending state cleared, newer response played');
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
