import './style.css';
import { startRecording, type RecorderStats } from './recorder';

type Step = 'cart' | 'shipping' | 'payment' | 'done';

const app = document.querySelector<HTMLDivElement>('#app')!;
const debug = document.querySelector<HTMLDivElement>('#rl-debug')!;

const recorder = startRecording((s: RecorderStats) => {
  const ratio = s.jsonBytes ? (s.wireBytes / s.jsonBytes) * 100 : 0;
  debug.textContent =
    `session ${s.sessionId.slice(0, 8)} · events ${s.eventsRecorded} · chunks ${s.chunksSent}` +
    (s.chunksFailed ? ` (failed ${s.chunksFailed})` : '') +
    ` · ${(s.wireBytes / 1024).toFixed(1)} KB sent (${ratio.toFixed(0)}% of raw)`;
});

let paymentAttempts = 0;

function go(step: Step) {
  location.hash = step;
  recorder.mark('step', { step });
  render(step);
}

function render(step: Step) {
  if (step === 'cart') {
    app.innerHTML = `
      <h1>Your cart</h1>
      <ul class="items">
        <li>Wireless mouse <span>$29.00</span></li>
        <li>USB-C hub <span>$45.00</span></li>
      </ul>
      <div class="row">
        <input id="coupon" placeholder="Coupon code" />
        <!-- Dead-click bait: this button has no handler -->
        <button id="apply-coupon" class="secondary">Apply</button>
      </div>
      <button id="next">Continue to shipping</button>`;
    app.querySelector('#next')!.addEventListener('click', () => go('shipping'));
  }

  if (step === 'shipping') {
    app.innerHTML = `
      <h1>Shipping</h1>
      <label>Full name <input id="name" autocomplete="off" /></label>
      <label>Email <input id="email" type="email" autocomplete="off" /></label>
      <label>Address <input id="address" autocomplete="off" /></label>
      <button id="next">Continue to payment</button>
      <p id="status" class="muted"></p>`;
    app.querySelector('#next')!.addEventListener('click', (e) => {
      const btn = e.currentTarget as HTMLButtonElement;
      btn.disabled = true;
      app.querySelector('#status')!.textContent = 'Checking address…';
      // A slow step: 3 s with only a status line, a likely spot for repeated clicks
      setTimeout(() => go('payment'), 3000);
    });
  }

  if (step === 'payment') {
    app.innerHTML = `
      <h1>Payment</h1>
      <label>Card number <input id="card" inputmode="numeric" autocomplete="off" /></label>
      <label>Expiry <input id="expiry" placeholder="MM/YY" autocomplete="off" /></label>
      <button id="pay">Place order</button>`;
    app.querySelector('#pay')!.addEventListener('click', () => {
      paymentAttempts += 1;
      if (paymentAttempts === 1) {
        // Uncaught error on the first try: the console plugin records it
        throw new Error('PaymentService: gateway timeout');
      }
      go('done');
    });
  }

  if (step === 'done') {
    app.innerHTML = `
      <h1>Order placed 🎉</h1>
      <p>Thanks! Open the player to watch this session.</p>
      <button id="restart" class="secondary">Start over</button>`;
    app.querySelector('#restart')!.addEventListener('click', () => {
      paymentAttempts = 0;
      go('cart');
    });
  }
}

const initial = (location.hash.slice(1) as Step) || 'cart';
render(['cart', 'shipping', 'payment', 'done'].includes(initial) ? initial : 'cart');
