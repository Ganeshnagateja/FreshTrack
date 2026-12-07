(() => {
  let scanner = null;
  let isRunning = false;
  const modal = document.getElementById('scannerModal');
  const input = document.getElementById('id_barcode');
  const message = document.getElementById('scannerMessage');
  const openButton = document.getElementById('openScanner');
  const closeButton = document.getElementById('closeScanner');
  const stopButton = document.getElementById('stopScanner');
  if (!modal || !openButton || !input) return;

  const setMessage = (text) => { if (message) message.textContent = text; };
  async function stopScanner() {
    if (scanner && isRunning) {
      try { await scanner.stop(); } catch (_) { /* the camera may already be stopped */ }
      try { scanner.clear(); } catch (_) { /* no rendered scanner to clear */ }
    }
    isRunning = false;
    scanner = null;
  }
  async function startScanner() {
    if (!window.Html5Qrcode) {
      setMessage('The scanner library could not be loaded. Enter the barcode manually.');
      return;
    }
    setMessage('Requesting camera access…');
    try {
      scanner = new Html5Qrcode('reader');
      const cameras = await Html5Qrcode.getCameras();
      if (!cameras || cameras.length === 0) {
        setMessage('No camera was found. You can still enter a code manually.');
        return;
      }
      const camera = cameras.find((item) => /back|rear|environment/i.test(item.label)) || cameras[0];
      await scanner.start(
        camera.id,
        { fps: 10, qrbox: { width: 240, height: 150 }, aspectRatio: 1.5 },
        async (decodedText) => {
          input.value = decodedText;
          input.dispatchEvent(new Event('input', { bubbles: true }));
          setMessage(`Captured code: ${decodedText}`);
          await stopScanner();
          modal.classList.remove('is-open');
          modal.setAttribute('aria-hidden', 'true');
          input.focus();
        },
        () => { /* Ignore frames with no matching barcode. */ }
      );
      isRunning = true;
      setMessage('Point your camera at a barcode or QR code.');
    } catch (error) {
      const details = error && error.message ? error.message : 'Camera access was not available.';
      setMessage(`${details} You can still type the code manually.`);
      await stopScanner();
    }
  }
  openButton.addEventListener('click', async () => {
    modal.classList.add('is-open');
    modal.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    await startScanner();
  });
  async function closeModal() {
    await stopScanner();
    modal.classList.remove('is-open');
    modal.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
  }
  closeButton?.addEventListener('click', closeModal);
  stopButton?.addEventListener('click', async () => {
    await stopScanner();
    setMessage('Camera stopped. Re-open the scanner to try again.');
  });
  modal.addEventListener('click', (event) => { if (event.target === modal) closeModal(); });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && modal.classList.contains('is-open')) closeModal(); });
  window.addEventListener('beforeunload', () => { if (scanner && isRunning) scanner.stop().catch(() => {}); });
})();
