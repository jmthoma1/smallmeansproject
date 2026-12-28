/* Small Means Project: GA4 audio-preview play tracking. */
(() => {
  'use strict';
  const active = new WeakSet();

  function isPreview(audio) {
    return audio instanceof HTMLAudioElement &&
      /(?:^|\/)preview\.mp3(?:[?#].*)?$/i.test(
        audio.currentSrc || audio.src ||
        audio.querySelector('source')?.getAttribute('src') || ''
      );
  }

  // A new play is counted only when playback actually begins. A pause,
  // resume, or buffering interruption does not count as another play.
  document.addEventListener('playing', (event) => {
    const audio = event.target;
    if (!isPreview(audio) || active.has(audio) ||
        typeof window.gtag !== 'function') return;

    const heading = document.querySelector('main h1, h1');
    const songTitle = (heading?.textContent || document.title)
      .replace(/\s+/g, ' ').trim().slice(0, 100);
    active.add(audio);
    window.gtag('event', 'song_preview_play', {
      song_title: songTitle
    });
  }, true);

  // A full replay after the sample ends counts as a new play.
  document.addEventListener('ended', (event) => {
    if (isPreview(event.target)) active.delete(event.target);
  }, true);
})();
