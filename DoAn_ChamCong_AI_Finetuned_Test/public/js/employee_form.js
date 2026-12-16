(() => {
    const password = document.getElementById('employee-password');
    const username = document.getElementById('employee-username');
    const confirmationField = document.querySelector('[data-password-confirmation]');
    const confirmation = document.getElementById('employee-password-confirm');
    const confirmationIndicator = document.querySelector('[data-password-confirm-indicator]');

    if (password && confirmationField && confirmation) {
        const validateConfirmation = () => {
            confirmation.setCustomValidity(
                !confirmation.disabled && confirmation.value !== '' && confirmation.value !== password.value
                    ? 'Mật khẩu xác nhận không khớp.' : ''
            );
        };
        const updateConfirmationVisibility = () => {
            password.required = password.dataset.passwordRequired === 'true'
                || (password.dataset.requiredForUsername === 'true' && Boolean(username?.value.trim()));
            const visible = password.value.length > 0 || confirmationField.dataset.hasError === 'true';
            confirmationField.hidden = !visible;
            confirmation.disabled = !visible;
            confirmation.required = visible && confirmationField.dataset.required === 'true'
                && (password.value.length > 0 || password.required);
            if (confirmationIndicator) confirmationIndicator.hidden = !confirmation.required;
            if (!visible) confirmation.value = '';
            validateConfirmation();
        };
        password.addEventListener('input', updateConfirmationVisibility);
        username?.addEventListener('input', updateConfirmationVisibility);
        confirmation.addEventListener('input', validateConfirmation);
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
