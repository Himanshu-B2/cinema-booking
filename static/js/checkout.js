document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('checkout-form');
  if (!form) return;

  const paymentMethodInput = document.getElementById('payment-method-input');
  const tabButtons = Array.from(document.querySelectorAll('.payment-tab[data-method]'));
  const panes = Array.from(document.querySelectorAll('.payment-pane[data-method]'));
  const payButton = document.getElementById('pay-now-btn');
  const clientErrorBanner = document.getElementById('checkout-client-error');

  const upiInput = document.getElementById('upi-id-input');
  const upiChips = Array.from(document.querySelectorAll('.upi-chip[data-handle]'));

  const cardNameInput = document.getElementById('card-name-input');
  const cardNumberInput = document.getElementById('card-number-input');
  const cardExpiryInput = document.getElementById('card-expiry-input');
  const cardCvvInput = document.getElementById('card-cvv-input');

  const bankRadios = Array.from(document.querySelectorAll('input[name="bank_name"]'));

  let isSubmitting = false;

  function setError(message) {
    if (!clientErrorBanner) return;
    if (message) {
      clientErrorBanner.textContent = message;
      clientErrorBanner.hidden = false;
    } else {
      clientErrorBanner.textContent = '';
      clientErrorBanner.hidden = true;
    }
  }

  function activateTab(method) {
    if (paymentMethodInput) {
      paymentMethodInput.value = method;
    }
    tabButtons.forEach((btn) => {
      const active = btn.dataset.method === method;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    panes.forEach((pane) => {
      const active = pane.dataset.method === method;
      pane.classList.toggle('active', active);
    });
    setError('');
  }

  tabButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      if (isSubmitting) return;
      activateTab(btn.dataset.method);
    });
  });

  // UPI quick-handle helper chips
  upiChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      if (!upiInput) return;
      const handle = chip.dataset.handle;
      const current = upiInput.value.trim();
      const username = current.includes('@') ? current.split('@')[0] : current;
      const prefix = username || 'bookyourshow.user';
      upiInput.value = `${prefix}${handle}`;
      upiInput.focus();
      setError('');
    });
  });

  // Format 16-digit card number into groups of 4
  if (cardNumberInput) {
    cardNumberInput.addEventListener('input', () => {
      const digits = cardNumberInput.value.replace(/\D/g, '').slice(0, 16);
      const groups = digits.match(/.{1,4}/g);
      cardNumberInput.value = groups ? groups.join(' ') : '';
    });
  }

  // Format expiry as MM/YY
  if (cardExpiryInput) {
    cardExpiryInput.addEventListener('input', () => {
      const digits = cardExpiryInput.value.replace(/\D/g, '').slice(0, 4);
      if (digits.length >= 3) {
        cardExpiryInput.value = `${digits.slice(0, 2)}/${digits.slice(2)}`;
      } else {
        cardExpiryInput.value = digits;
      }
    });
  }

  // Digits only for CVV
  if (cardCvvInput) {
    cardCvvInput.addEventListener('input', () => {
      cardCvvInput.value = cardCvvInput.value.replace(/\D/g, '').slice(0, 4);
    });
  }

  function validateActivePaymentMethod() {
    const method = paymentMethodInput ? paymentMethodInput.value : 'UPI';

    if (method === 'UPI') {
      const upi = upiInput ? upiInput.value.trim() : '';
      if (!/^[a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,}$/.test(upi)) {
        return 'Please enter a valid UPI ID (e.g. username@upi).';
      }
      return '';
    }

    if (method === 'Card') {
      const holder = cardNameInput ? cardNameInput.value.trim() : '';
      const digits = cardNumberInput ? cardNumberInput.value.replace(/\s+/g, '') : '';
      const expiry = cardExpiryInput ? cardExpiryInput.value.trim() : '';
      const cvv = cardCvvInput ? cardCvvInput.value.trim() : '';

      if (!holder) {
        return 'Please enter the cardholder name.';
      }
      if (!/^\d{16}$/.test(digits)) {
        return 'Please enter a valid 16-digit card number.';
      }
      if (!/^(0[1-9]|1[0-2])\/\d{2}$/.test(expiry)) {
        return 'Please enter a valid expiry date in MM/YY format.';
      }
      if (!/^\d{3,4}$/.test(cvv)) {
        return 'Please enter a valid 3 or 4-digit CVV.';
      }
      return '';
    }

    if (method === 'Net Banking') {
      const selectedBank = bankRadios.some((radio) => radio.checked);
      if (!selectedBank) {
        return 'Please select a bank to proceed with Net Banking.';
      }
      return '';
    }

    return 'Please select a payment method.';
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (isSubmitting) return;

    const validationError = validateActivePaymentMethod();
    if (validationError) {
      setError(validationError);
      return;
    }

    setError('');
    isSubmitting = true;

    if (payButton) {
      payButton.disabled = true;
      payButton.innerHTML = '<span class="btn-spinner" aria-hidden="true"></span><span>Processing Payment...</span>';
    }

    window.setTimeout(() => {
      form.submit();
    }, 1500);
  });

  // Initialize active tab from server-rendered value
  activateTab((paymentMethodInput && paymentMethodInput.value) || 'UPI');
});
