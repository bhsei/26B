const form = document.getElementById('login-form');
const message = document.getElementById('login-status');
const button = document.getElementById('login-btn');
form.addEventListener('submit', async event => {
  event.preventDefault();
  button.disabled = true;
  message.textContent = 'Signing in…';
  try {
    await globalThis.OutliersFeedback.withTimeout(async signal => {
      const response = await fetch('/api/auth/login', {
        method: 'POST', credentials: 'same-origin', signal,
        headers: {'Content-Type': 'application/json', 'X-Requested-With': 'OutliersAAC'},
        body: JSON.stringify({
          email: document.getElementById('email').value,
          password: document.getElementById('password').value
        })
      });
      return globalThis.OutliersFeedback.readResponse(response);
    }, 5000);
    document.getElementById('password').value = '';
    window.location.assign('/app');
  } catch (error) {
    message.textContent = error.message || 'Could not reach the server. Try again.';
    document.getElementById('password').value = '';
    button.disabled = false;
  }
});
