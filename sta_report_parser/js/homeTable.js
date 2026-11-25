// homeTable.js - Specific logic for Level 0 Dashboard

document.addEventListener('DOMContentLoaded', () => {
    // Add a search filter to the dashboard
    const searchInput = document.createElement('input');
    searchInput.type = 'text';
    searchInput.placeholder = 'Search versions or blocks...';
    searchInput.style.padding = '0.5rem';
    searchInput.style.marginBottom = '1rem';
    searchInput.style.borderRadius = '0.25rem';
    searchInput.style.border = '1px solid var(--border-color)';
    searchInput.style.background = 'var(--bg-secondary)';
    searchInput.style.color = 'var(--text-main)';
    searchInput.style.width = '100%';
    
    const dashboard = document.querySelector('header');
    if (dashboard) {
        dashboard.appendChild(searchInput);
    }
    
    searchInput.addEventListener('input', (e) => {
        const term = e.target.value.toLowerCase();
        document.querySelectorAll('tbody tr').forEach(tr => {
            const text = tr.innerText.toLowerCase();
            tr.style.display = text.includes(term) ? '' : 'none';
        });
    });
    
    // Add logic to color cells based on violation status
    document.querySelectorAll('td').forEach(td => {
        const val = parseFloat(td.innerText);
        if (td.innerText.includes('-') && !isNaN(val) && val < 0) {
            td.classList.add('fail');
        } else if (val === 0) {
            td.classList.add('pass');
        }
    });
});
