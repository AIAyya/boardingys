function fromBase64URL(value) {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
  return Uint8Array.from(atob(base64), character => character.charCodeAt(0));
}

function toBase64URL(buffer) {
  const characters = Array.from(new Uint8Array(buffer), byte => String.fromCharCode(byte));
  return btoa(characters.join('')).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function publicKeyOptions(options, registering) {
  const publicKey = { ...options, challenge: fromBase64URL(options.challenge) };
  if (registering) {
    publicKey.user = { ...options.user, id: fromBase64URL(options.user.id) };
    publicKey.excludeCredentials = (options.excludeCredentials || []).map(descriptor => ({
      ...descriptor, id: fromBase64URL(descriptor.id),
    }));
  } else {
    publicKey.allowCredentials = (options.allowCredentials || []).map(descriptor => ({
      ...descriptor, id: fromBase64URL(descriptor.id),
    }));
  }
  return publicKey;
}

function credentialJSON(credential, registering) {
  if (typeof credential.toJSON === 'function') return credential.toJSON();
  const response = credential.response;
  const encoded = { clientDataJSON: toBase64URL(response.clientDataJSON) };
  if (registering) {
    encoded.attestationObject = toBase64URL(response.attestationObject);
    encoded.transports = response.getTransports?.();
  } else {
    encoded.authenticatorData = toBase64URL(response.authenticatorData);
    encoded.signature = toBase64URL(response.signature);
    encoded.userHandle = response.userHandle ? toBase64URL(response.userHandle) : null;
  }
  return {
    id: credential.id,
    rawId: toBase64URL(credential.rawId),
    type: credential.type,
    authenticatorAttachment: credential.authenticatorAttachment,
    response: encoded,
  };
}

class PasskeyRequestError extends Error {}

for (const form of document.querySelectorAll('[data-passkey]')) {
  const button = form.querySelector('[data-passkey-button]');
  const help = form.querySelector('[data-passkey-help]');
  const status = form.querySelector('[data-passkey-status]');
  const registering = form.dataset.passkey === 'register';
  const showStatus = message => {
    status.textContent = message;
    status.hidden = !message;
  };

  if (!window.isSecureContext || !window.PublicKeyCredential || !navigator.credentials) {
    showStatus(registering
      ? 'Ключи доступа недоступны в этом браузере или по этому адресу.'
      : 'Ключи доступа здесь недоступны. Вы можете войти по паролю.');
    continue;
  }

  const failureMessage = registering
    ? 'Не удалось добавить ключ доступа. Попробуйте ещё раз.'
    : 'Не удалось войти с ключом доступа. Повторите попытку или введите пароль.';
  const csrfToken = form.querySelector('[name="csrfmiddlewaretoken"]').value;
  const request = async (url, body) => {
    const response = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(body),
    });
    if (!response.headers.get('Content-Type')?.includes('application/json')) {
      throw new PasskeyRequestError(failureMessage);
    }
    const data = await response.json();
    if (!response.ok) throw new PasskeyRequestError(data.error || failureMessage);
    return data;
  };

  // Keep the authenticator call in the click gesture when the challenge is ready.
  let prepared = null;
  let pending = null;
  const prepare = () => {
    pending = request(form.dataset.options, {}).then(data => {
      prepared = { data, usableUntil: Date.now() + 120000 };
      return data;
    }).catch(() => null).finally(() => { pending = null; });
  };
  prepare();
  button.hidden = false;
  if (help) help.hidden = false;

  form.addEventListener('submit', event => event.preventDefault());
  button.addEventListener('click', async () => {
    button.disabled = true;
    showStatus('');
    try {
      const options = prepared && prepared.usableUntil > Date.now()
        ? prepared.data
        : (await pending) || await request(form.dataset.options, {});
      prepared = null;
      if (options.origin !== window.location.origin) {
        showStatus(`Откройте Boardlog по адресу ${options.origin}, чтобы использовать ключ доступа.`);
        return;
      }
      const publicKey = publicKeyOptions(options.publicKey, registering);
      const credential = registering
        ? await navigator.credentials.create({ publicKey })
        : await navigator.credentials.get({ publicKey });
      if (!credential) throw new Error(failureMessage);
      const result = await request(form.dataset.verify, {
        challenge: options.publicKey.challenge,
        credential: credentialJSON(credential, registering),
        next: form.dataset.next || '',
      });
      window.location.assign(result.redirect);
    } catch (error) {
      const canceled = error.name === 'NotAllowedError' || error.name === 'AbortError';
      const canceledMessage = registering
        ? 'Добавление ключа отменено или недоступно на устройстве.'
        : 'Проверка ключа отменена или недоступна. Вы можете войти по паролю.';
      const requestMessage = error instanceof PasskeyRequestError ? error.message : failureMessage;
      showStatus(canceled ? canceledMessage : requestMessage);
      prepare();
    } finally {
      button.disabled = false;
    }
  });
}
