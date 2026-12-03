const SAMPLE_MS = 250;
const ARRIVAL_FRAMES = 2;
const DEPARTURE_FRAMES = 10;

export function observeApproach(
  { onApproach, onDeparture, onUnavailable },
  loadDetector = async () => (await import('./personDetector.js')).createPersonDetector(),
) {
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  let stopped = false;
  let stream;
  let detector;
  let timer;

  function stop() {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    detector?.close();
    stream?.getTracks().forEach((track) => track.stop());
    video.srcObject = null;
  }

  function unavailable() {
    if (stopped) return;
    stop();
    onUnavailable();
  }

  async function monitor() {
    if (!navigator.mediaDevices?.getUserMedia) throw Error('camera unavailable');
    const camera = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 320 }, height: { ideal: 240 }, facingMode: 'user' },
      audio: false,
    });
    if (stopped) {
      camera.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = camera;
    stream.getVideoTracks().forEach((track) => track.addEventListener('ended', unavailable, { once: true }));
    video.srcObject = stream;
    await video.play();
    if (stopped) return;

    const loadedDetector = await loadDetector();
    if (stopped) {
      loadedDetector.close();
      return;
    }
    detector = loadedDetector;

    let lastVideoTime = -1;
    let occupied = false;
    let consecutiveFrames = 0;
    timer = setInterval(() => {
      if (document.hidden || video.readyState < 2) {
        consecutiveFrames = 0;
        return;
      }
      if (video.currentTime === lastVideoTime) return;
      lastVideoTime = video.currentTime;

      let personPresent;
      try {
        personPresent = detector.hasPerson(video, performance.now());
      } catch {
        unavailable();
        return;
      }
      if (personPresent === occupied) {
        consecutiveFrames = 0;
        return;
      }

      consecutiveFrames++;
      if (consecutiveFrames < (personPresent ? ARRIVAL_FRAMES : DEPARTURE_FRAMES)) return;
      occupied = personPresent;
      consecutiveFrames = 0;
      if (occupied) onApproach();
      else onDeparture();
    }, SAMPLE_MS);
  }

  monitor().catch(unavailable);
  return stop;
}
