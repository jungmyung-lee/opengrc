(() => {
  const routeNames = {
    dashboard: 'Dashboard', 'my-work': 'My Work', projects: 'Projects', issues: 'Issues', actions: 'Actions',
    matrix: 'Risk & Control Matrix', testing: 'Control Testing', 'data-checks': 'Data Checks', evidence: 'Evidence',
    reports: 'Reports', suggestions: 'AI Suggestions', 'ai-runs': 'AI Run Log', administration: 'Organization',
    members: 'Members', history: 'Audit History'
  };
  const nav = [...document.querySelectorAll('[data-route]')];
  const toast = document.querySelector('#toast');
  const searchDialog = document.querySelector('#search-dialog');
  let toastTimer;
  let statusMode = 0;

  const notify = (message) => {
    toast.textContent = message;
    toast.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('visible'), 2400);
  };

  function navigate(route) {
    if (!routeNames[route]) return;
    nav.forEach((link) => {
      const active = link.dataset.route === route;
      link.classList.toggle('active', active);
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    document.querySelector('#crumb-current').textContent = routeNames[route];
    document.querySelector('#dashboard-content').hidden = route !== 'dashboard';
    document.querySelector('#feature-pending').hidden = route === 'dashboard';
    if (route !== 'dashboard') {
      document.querySelector('#page-title').textContent = routeNames[route];
      document.querySelector('#page-subtitle').textContent = 'Workspace destination';
      document.querySelector('#pending-title').textContent = routeNames[route];
    } else {
      document.querySelector('#page-title').innerHTML = 'Good morning, Alex <span class="wave">✳</span>';
      document.querySelector('#page-subtitle').textContent = 'Here’s what’s moving across your audit portfolio.';
    }
    document.querySelector('#sidebar').classList.remove('open');
    document.querySelector('#scrim').classList.remove('visible');
    document.querySelector('#menu-toggle').setAttribute('aria-expanded', 'false');
    document.querySelector('#menu-toggle').setAttribute('aria-label', 'Open navigation');
  }

  nav.forEach((link) => link.addEventListener('click', (event) => {
    event.preventDefault();
    const route = link.dataset.route;
    history.replaceState(null, '', `#${route}`);
    navigate(route);
  }));
  document.querySelectorAll('[data-route-link]').forEach((button) => button.addEventListener('click', () => {
    const route = button.dataset.routeLink;
    history.replaceState(null, '', `#${route}`);
    navigate(route);
  }));

  const menuToggle = document.querySelector('#menu-toggle');
  menuToggle.addEventListener('click', () => {
    const open = document.querySelector('#sidebar').classList.toggle('open');
    document.querySelector('#scrim').classList.toggle('visible', open);
    menuToggle.setAttribute('aria-expanded', String(open));
    menuToggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
  });
  document.querySelector('#scrim').addEventListener('click', () => {
    document.querySelector('#sidebar').classList.remove('open');
    document.querySelector('#scrim').classList.remove('visible');
    menuToggle.setAttribute('aria-expanded', 'false');
    menuToggle.setAttribute('aria-label', 'Open navigation');
  });

  function filterProjects() {
    const query = document.querySelector('#project-filter').value.trim().toLowerCase();
    const statusLabels = ['All statuses', 'Planning', 'Fieldwork', 'Reporting', 'Closed'];
    const chosen = statusLabels[statusMode];
    const rows = [...document.querySelectorAll('#project-rows tr')];
    let shown = 0;
    rows.forEach((row) => {
      const visible = (statusMode === 0 || row.dataset.status === chosen) && row.textContent.toLowerCase().includes(query);
      row.hidden = !visible;
      shown += Number(visible);
    });
    document.querySelector('#row-count').textContent = String(shown);
  }
  document.querySelector('#project-filter').addEventListener('input', filterProjects);
  document.querySelector('#status-filter').addEventListener('click', (event) => {
    statusMode = (statusMode + 1) % 5;
    const labels = ['All statuses', 'Planning', 'Fieldwork', 'Reporting', 'Closed'];
    event.currentTarget.innerHTML = `${labels[statusMode]} <span>⌄</span>`;
    filterProjects();
  });

  function openSearch() {
    searchDialog.showModal();
    document.querySelector('#global-search').focus();
  }
  document.querySelector('#search-trigger').addEventListener('click', openSearch);
  document.addEventListener('keydown', (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      openSearch();
    }
    if (event.key === 'Escape' && document.querySelector('#sidebar').classList.contains('open')) {
      document.querySelector('#scrim').click();
    }
  });
  document.querySelector('#global-search').addEventListener('input', (event) => {
    const query = event.target.value.trim().toLowerCase();
    document.querySelectorAll('#search-results button').forEach((button) => {
      button.hidden = !button.textContent.toLowerCase().includes(query);
    });
  });
  searchDialog.addEventListener('close', () => {
    const route = searchDialog.returnValue;
    if (route && routeNames[route]) {
      history.replaceState(null, '', `#${route}`);
      navigate(route);
    }
  });

  document.querySelector('#theme-toggle').addEventListener('click', () => {
    document.body.classList.toggle('dark');
    notify(document.body.classList.contains('dark') ? 'Dark theme enabled for this session.' : 'Light theme enabled for this session.');
  });
  document.querySelector('#export-button').addEventListener('click', () => notify('Report export needs a confirmed backend endpoint.'));
  document.querySelector('[data-action="new-project"]').addEventListener('click', () => notify('Project creation needs a confirmed backend contract.'));
  document.querySelector('.org-switch').addEventListener('click', () => notify('Organization switching is disabled in this single-tenant demo.'));
  document.querySelector('.profile').addEventListener('click', () => notify('Profile and session controls require Django authentication integration.'));
  document.querySelector('.notification-button').addEventListener('click', () => notify('No live notification service is connected.'));
  document.querySelectorAll('.row-more').forEach((button) => button.addEventListener('click', () => notify('Project actions are unavailable in mock mode.')));
  document.querySelectorAll('.pagination-button').forEach((button) => button.addEventListener('click', () => notify('Pagination is shown as a UI example; only the first four sample projects are included.')));

  const initial = location.hash.slice(1);
  if (routeNames[initial] && initial !== 'dashboard') navigate(initial);
})();
