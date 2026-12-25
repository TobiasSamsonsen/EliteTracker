/* The contact form (kontakt.html): one message, written straight to Firestore's `feedback` collection, where
   the rules let anyone create one and nobody read any (firestore.rules). No account is made for it. */
(() => {
  const TEXT = {
    no: { sending: 'Sender …', sent: 'Takk! Meldingen er sendt.', error: 'Meldingen ble ikke sendt. Prøv igjen om litt.', short: 'Skriv litt mer.' },
    en: { sending: 'Sending …', sent: 'Thank you! Your message is sent.', error: 'The message was not sent. Try again in a moment.', short: 'Write a little more.' },
  };
  const form = document.getElementById('contact-form');
  const status = document.getElementById('contact-status');
  const lang = () => (document.documentElement.dataset.lang === 'en' ? 'en' : 'no');

  const buttons = document.querySelectorAll('button[data-lang]');
  function setLang(next) {
    document.documentElement.dataset.lang = next;
    document.documentElement.lang = next === 'en' ? 'en' : 'nb';
    try { localStorage.setItem('lang', next); } catch (error) { /* this visit only */ }
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.lang === next));
    if (status.dataset.state) status.textContent = TEXT[next][status.dataset.state];
  }
  for (const button of buttons) button.addEventListener('click', () => setLang(button.dataset.lang));
  setLang(lang());

  function say(state) {
    status.dataset.state = state;
    status.textContent = TEXT[lang()][state];
    status.hidden = false;
  }

  /* The page of ours the reader came from: often what the message is about. Its path only. */
  function cameFrom() {
    try {
      const from = new URL(document.referrer);
      return from.origin === location.origin ? from.pathname.slice(0, 200) : '';
    } catch (error) { return ''; }
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = form.elements.text.value.trim();
    if (text.length < 5) { say('short'); return; }
    if (form.elements.website.value) { say('sent'); return; }      // a bot
    const button = form.querySelector('.contact__send');
    button.disabled = true;
    say('sending');
    try {
      const config = predictConfig();
      const write = feedbackWrite(config, { text, reply: form.elements.reply.value.trim(), page: cameFrom(), lang: lang() === 'en' ? 'en' : 'nb' });
      const reply = await fetch(`${config.firestoreBase}/projects/${config.project}/databases/(default)/documents:commit`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ writes: [write] }),
      });
      if (!reply.ok) throw new Error(String(reply.status));
      form.reset();
      say('sent');
    } catch (error) {
      say('error');                                              // what was written stays in the form
    }
    button.disabled = false;
  });
})();
