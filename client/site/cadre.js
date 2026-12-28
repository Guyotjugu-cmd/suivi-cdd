// Dans Streamlit, le site est affiché dans un cadre : on lui dit que la page est prête,
// et on laisse la place des deux icônes de Streamlit sous la barre d'onglets.
if (window.parent !== window) {
  document.documentElement.classList.add('cadre');
  const dire = (type, plus) => window.parent.postMessage({ isStreamlitMessage: true, type, ...plus }, '*');
  dire('streamlit:componentReady', { apiVersion: 1 });
  dire('streamlit:setFrameHeight', { height: window.innerHeight || 700 });
}
