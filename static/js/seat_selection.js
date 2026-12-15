document.addEventListener('DOMContentLoaded', () => {
  const container = document.getElementById('seat-selector-app');
  if (!container) return;

  const apiUrl = container.dataset.apiUrl;
  const ticketPrice = parseFloat(container.dataset.ticketPrice || '0');
  const seatButtons = Array.from(container.querySelectorAll('.seat[data-seat]'));
  const selectedSeatsDisplay = document.getElementById('selected-seats-display');
  const seatCountDisplay = document.getElementById('seat-count-display');
  const totalPriceDisplay = document.getElementById('total-price-display');
  const hiddenSeatsInput = document.getElementById('selected-seats-input');
  const confirmButton = document.getElementById('confirm-booking-btn');

  const selectedSeats = new Set();

  function sortSeats(seats) {
    return Array.from(seats).sort((a, b) => {
      const rowA = a.charAt(0);
      const rowB = b.charAt(0);
      if (rowA !== rowB) return rowA.localeCompare(rowB);
      return parseInt(a.slice(1), 10) - parseInt(b.slice(1), 10);
    });
  }

  function updateSummary() {
    const ordered = sortSeats(selectedSeats);
    const total = ordered.length * ticketPrice;

    if (selectedSeatsDisplay) {
      selectedSeatsDisplay.textContent = ordered.length ? ordered.join(', ') : 'None';
    }
    if (seatCountDisplay) {
      seatCountDisplay.textContent = String(ordered.length);
    }
    if (totalPriceDisplay) {
      totalPriceDisplay.textContent = `₹${total.toFixed(2)}`;
    }
    if (hiddenSeatsInput) {
      hiddenSeatsInput.value = ordered.join(',');
    }
    if (confirmButton) {
      confirmButton.disabled = ordered.length === 0;
    }
  }

  function applyBookedSeats(bookedList) {
    const bookedSet = new Set((bookedList || []).map((s) => s.toUpperCase()));

    seatButtons.forEach((btn) => {
      const seatCode = btn.dataset.seat.toUpperCase();
      if (bookedSet.has(seatCode)) {
        selectedSeats.delete(seatCode);
        btn.disabled = true;
        btn.classList.remove('seat-selected');
        btn.classList.add('seat-booked');
        btn.setAttribute('aria-disabled', 'true');
        btn.title = `${seatCode} - Already Booked`;
      } else {
        btn.disabled = false;
        btn.classList.remove('seat-booked');
        btn.removeAttribute('aria-disabled');
        btn.title = `Seat ${seatCode}`;
      }
    });

    updateSummary();
  }

  async function refreshBookedSeats() {
    if (!apiUrl) return;
    try {
      const response = await fetch(apiUrl, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      });
      if (!response.ok) return;
      const data = await response.json();
      applyBookedSeats(data.booked_seats);
    } catch (err) {
      console.error('Could not refresh booked seats:', err);
    }
  }

  seatButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.disabled || btn.classList.contains('seat-booked')) return;
      const seatCode = btn.dataset.seat.toUpperCase();

      if (selectedSeats.has(seatCode)) {
        selectedSeats.delete(seatCode);
        btn.classList.remove('seat-selected');
      } else {
        selectedSeats.add(seatCode);
        btn.classList.add('seat-selected');
      }
      updateSummary();
    });
  });

  // Dynamically fetch live booked seats from the backend on load and back-forward navigation.
  refreshBookedSeats();
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) {
      refreshBookedSeats();
    }
  });
});
