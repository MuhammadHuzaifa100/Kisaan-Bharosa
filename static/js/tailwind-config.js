// Tailwind Play build configuration. Kept in its own file so the page needs no inline
// script and the content security policy can stay strict about scripts.
tailwind.config = {
    theme: {
        extend: {
            colors: {
                primary: '#0F5132',
                'primary-dark': '#0A3622',
                'primary-light': '#E8F5E9',
            },
        },
    },
};
