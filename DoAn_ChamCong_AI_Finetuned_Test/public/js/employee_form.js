(() => {
    const password = document.getElementById('employee-password');
    const confirmationField = document.querySelector('[data-password-confirmation]');
    const confirmation = document.getElementById('employee-password-confirm');
    const confirmationIndicator = document.querySelector('[data-password-confirm-indicator]');

    if (password && confirmationField && confirmation) {
        const updateConfirmationVisibility = () => {
            const visible = password.value.length > 0 || confirmationField.dataset.hasError === 'true';
            confirmationField.hidden = !visible;
            confirmation.required = visible && confirmationField.dataset.required === 'true';
            if (confirmationIndicator) confirmationIndicator.hidden = !confirmation.required;
            if (!visible) confirmation.value = '';
        };
        password.addEventListener('input', updateConfirmationVisibility);
        updateConfirmationVisibility();
    }

    document.querySelectorAll('[data-password-toggle]').forEach((button) => {
        const input = document.getElementById(button.dataset.passwordToggle);
        if (!input) return;

        button.addEventListener('click', () => {
            const visible = input.type === 'password';
            input.type = visible ? 'text' : 'password';
            button.textContent = visible ? 'Ẩn' : 'Hiện';
            button.setAttribute('aria-pressed', String(visible));
        });
    });
})();
