// Loaded at the end of <body> by base.html, after Plotly on the pages that use it,
// so the page and window.Plotly are both ready when this runs.

const pageData = JSON.parse(document.getElementById('page-data')?.textContent || '{}');


const actions = {
    'toggle-theme': () => toggleTheme(),
    'toggle-type-menu': button => toggleTypeMenu(button),
    'set-type': option => changeColumnType(option.closest('[data-column-card]').dataset.columnName, option.dataset.type),
    'open-scatter': row => openScatterModal(pageData.correlations[Number(row.dataset.corrIndex)]),
    'close-modal': () => closeScatterModal(),
};

document.addEventListener('click', event => {
    // Clicking outside a column's menu closes it; clicking the dimmed backdrop closes the modal
    if (!event.target.closest('.col-actions')) closeTypeMenus();
    if (event.target.id === 'scatterModal') closeScatterModal();

    const trigger = event.target.closest('[data-action]');
    if (trigger) actions[trigger.dataset.action]?.(trigger);
});


// Theme
function applyTheme(isDark) {
    document.body.classList.toggle('dark-theme', isDark);
    document.getElementById('theme-toggle').textContent = isDark ? 'Toggle Light Mode' : 'Toggle Dark Mode';
}

function toggleTheme() {
    const isDark = !document.body.classList.contains('dark-theme');
    localStorage.setItem('theme', isDark ? 'dark' : 'light');
    applyTheme(isDark);
}


// Changing a column's type
function closeTypeMenus() {
    document.querySelectorAll('.type-menu-dropdown.is-open').forEach(menu => menu.classList.remove('is-open'));
}

function toggleTypeMenu(button) {
    const menu = button.closest('.col-actions').querySelector('.type-menu-dropdown');
    const wasOpen = menu.classList.contains('is-open');
    closeTypeMenus();
    menu.classList.toggle('is-open', !wasOpen);
}

async function changeColumnType(columnName, newType) {
    const body = new FormData();
    body.append('column_name', columnName);
    body.append('new_type', newType);
    const reportId = encodeURIComponent(pageData.report_id);

    try {
        const response = await fetch(`/update_column_type/${reportId}`, { method: 'POST', body });
        if (response.ok) {
            window.location.href = `/reports/${reportId}`;
        } else {
            const error = await response.json();
            showErrorToast(error.detail || 'Error updating column type.');
        }
    } catch (error) {
        console.error(error);
        showErrorToast('Failed to connect to the server.');
    }
}

function showErrorToast(message) {
    let toast = document.getElementById('error-toast');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'error-toast';
        toast.className = 'toast-notification';
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 4000);
}


// Charts
const CHART_COLORS = { paper_bgcolor: '#ffffff', plot_bgcolor: '#ffffff', font: { color: '#0f172a' } };

function renderHeatmap() {
    const matrix = pageData.correlation_matrix;
    if (!matrix || matrix.columns.length < 2) {
        document.getElementById('globalCorr').innerHTML =
            '<div class="chart-empty">Need at least two numeric or boolean columns to render the correlation matrix.</div>';
        return;
    }
    Plotly.newPlot('globalCorr',
        [{ z: matrix.matrix, x: matrix.columns, y: matrix.columns, type: 'heatmap', colorscale: 'RdBu', zmin: -1, zmax: 1 }],
        { title: 'Pearson Correlation Matrix', autosize: true, height: 520, ...CHART_COLORS });
}

// A column's chart payload, built on the server (analysis_utils.py)
function renderColumnPlot(plot, elementId, columnName) {
    if (!plot || !document.getElementById(elementId)) return;
    let trace, layout;

    switch (plot.type) {
        case 'histogram_binned':
            trace = { x: plot.x, y: plot.y, type: 'bar', customdata: plot.customdata, hovertemplate: '%{customdata}<extra></extra>', marker: { color: '#2b8cbe' } };
            layout = { title: `Histogram - ${columnName}`, xaxis: { title: columnName }, yaxis: { title: 'Frequency' }, bargap: 0 };
            break;
        case 'bar':
            trace = { x: plot.labels, y: plot.values, type: 'bar', marker: { color: '#fdae61' } };
            layout = { title: `Count per category - ${columnName}`, xaxis: { title: columnName }, yaxis: { title: 'Count' } };
            break;
        case 'pie':
            trace = { labels: plot.labels, values: plot.values, type: 'pie' };
            layout = { title: `Distribution - ${columnName}` };
            break;
        case 'boxplot_precomputed':
            trace = {
                type: 'box', name: columnName, orientation: 'h',
                q1: [plot.q1], median: [plot.median], q3: [plot.q3], lowerfence: [plot.lowerfence], upperfence: [plot.upperfence],
                x: plot.outliers.length ? [plot.outliers] : undefined,
                boxpoints: 'all', jitter: 0, pointpos: 0, marker: { color: '#1d4ed8', symbol: 'circle-open' }, line: { color: '#1d4ed8' }
            };
            layout = { title: `Boxplot - ${columnName}` };
            break;
        default:
            return;
    }
    Plotly.newPlot(elementId, [trace], { ...layout, autosize: true, ...CHART_COLORS });
}

function openScatterModal(pair) {
    document.getElementById('modalTitle').textContent = `${pair.col1} vs ${pair.col2}`;
    document.getElementById('scatterModal').classList.add('active');
    Plotly.newPlot('scatterPlotDiv',
        [{ x: pair.scatter_x, y: pair.scatter_y, mode: 'markers', type: 'scatter',
           marker: { size: 8, color: '#4f46e5', opacity: 0.6, line: { width: 1, color: '#312e81' } } }],
        { margin: { t: 20, l: 50, r: 20, b: 40 }, xaxis: { title: pair.col1, gridcolor: '#f1f5f9' }, yaxis: { title: pair.col2, gridcolor: '#f1f5f9' }, ...CHART_COLORS },
        { responsive: true });
}

function closeScatterModal() {
    document.getElementById('scatterModal')?.classList.remove('active');
}


// Start
const saved = localStorage.getItem('theme');
applyTheme(saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches));

const page = document.body.dataset.page;
if (page === 'results') {
    renderHeatmap();
} else if (page === 'column') {
    renderColumnPlot(pageData.plot, 'colChart', pageData.column_name);
    renderColumnPlot(pageData.boxplot, 'boxplotChart', pageData.column_name);
} else if (page === 'upload') {
    // Swap the button for the spinner so the form can't be sent twice
    document.getElementById('upload-form').addEventListener('submit', () => {
        document.getElementById('submit-btn').style.display = 'none';
        document.getElementById('loading-spinner').classList.add('is-visible');
    });
}
