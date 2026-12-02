// Loaded at the end of <body>, after Plotly, so the page and Plotly are ready when this runs

const pageData = JSON.parse(document.getElementById('page-data')?.textContent || '{}');


const actions = {
    'toggle-theme': () => toggleTheme(),
    'toggle-type-menu': button => toggleTypeMenu(button),
    'set-type': option => changeColumnType(option.closest('[data-column-card]').dataset.columnName, option.dataset.type),
    'open-scatter': row => openPairModal(pageData.correlations[Number(row.dataset.corrIndex)]),
    'open-association': row => openPairModal(pageData.associations[Number(row.dataset.assocIndex)]),
    'close-modal': () => closeScatterModal(),
    'show-matrix': button => showMatrix(button),
};

document.addEventListener('click', event => {
    if (!event.target.closest('.col-actions')) closeTypeMenus();
    if (event.target.id === 'scatterModal') closeScatterModal();

    const trigger = event.target.closest('[data-action]');
    if (trigger) actions[trigger.dataset.action]?.(trigger);
});


// Theme
function applyTheme(isDark) {
    document.body.classList.toggle('dark-theme', isDark);
    document.getElementById('theme-toggle').textContent = isDark ? 'Light mode' : 'Dark mode';
}

function toggleTheme() {
    const isDark = !document.body.classList.contains('dark-theme');
    localStorage.setItem('theme', isDark ? 'dark' : 'light');
    applyTheme(isDark);
    // Recolour the charts already on the page
    const c = themeColors();
    document.querySelectorAll('.js-plotly-plot').forEach(chart => Plotly.relayout(chart, {
        paper_bgcolor: c.surface, plot_bgcolor: c.surface, 'font.color': c.text,
        'xaxis.gridcolor': c.grid, 'yaxis.gridcolor': c.grid, 'xaxis.zerolinecolor': c.grid, 'yaxis.zerolinecolor': c.grid,
    }));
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
// Charts take the page's colours (CSS variables), so they follow light and dark mode
function themeColors() {
    const css = getComputedStyle(document.body);
    const get = name => css.getPropertyValue(name).trim();
    return { surface: get('--surface'), text: get('--text'), grid: get('--border') };
}

function themed(layout) {
    const c = themeColors();
    const axis = extra => ({ gridcolor: c.grid, zerolinecolor: c.grid, ...extra });
    return { ...layout, paper_bgcolor: c.surface, plot_bgcolor: c.surface, font: { color: c.text },
             xaxis: axis(layout.xaxis), yaxis: axis(layout.yaxis) };
}

const MATRICES = {
    pearson: { data: pageData.correlation_matrix },
    spearman: { data: pageData.spearman_matrix },
};

function renderHeatmap(method = 'pearson') {
    const { data: matrix } = MATRICES[method];
    if (!matrix || matrix.columns.length < 2) {
        document.getElementById('globalCorr').innerHTML =
            '<div class="chart-empty">Need at least two numeric or boolean columns to render the correlation matrix.</div>';
        return;
    }
    Plotly.react('globalCorr',
        [{ z: matrix.matrix, x: matrix.columns, y: matrix.columns, type: 'heatmap', colorscale: 'RdBu', zmin: -1, zmax: 1 }],
        themed({ autosize: true, height: 440, margin: { t: 10, r: 20, b: 60, l: 100 } }));
}

function showMatrix(button) {
    button.parentElement.querySelectorAll('button').forEach(b => b.classList.toggle('is-active', b === button));
    renderHeatmap(button.dataset.method);
}

function renderColumnPlot(plot, elementId, columnName) {
    if (!plot || !document.getElementById(elementId)) return;
    let trace, layout;

    switch (plot.type) {
        case 'histogram_binned':
            trace = { x: plot.x, y: plot.y, type: 'bar', customdata: plot.customdata, hovertemplate: '%{customdata}<extra></extra>', marker: { color: '#2b8cbe' } };
            layout = { title: 'Histogram', xaxis: { title: columnName }, yaxis: { title: 'Frequency' }, bargap: 0.02 };
            break;
        case 'bar':
            trace = { x: plot.labels, y: plot.values, type: 'bar', marker: { color: '#fdae61' } };
            layout = { title: 'Count per category', xaxis: { title: columnName }, yaxis: { title: 'Count' } };
            break;
        case 'pie':
            trace = { labels: plot.labels, values: plot.values, type: 'pie' };
            layout = { title: 'Share of values' };
            break;
        case 'boxplot_precomputed':
            trace = {
                type: 'box', name: columnName, orientation: 'h',
                q1: [plot.q1], median: [plot.median], q3: [plot.q3], lowerfence: [plot.lowerfence], upperfence: [plot.upperfence],
                x: plot.outliers.length ? [plot.outliers] : undefined,
                boxpoints: 'all', jitter: 0, pointpos: 0, marker: { color: '#1d4ed8', symbol: 'circle-open' }, line: { color: '#1d4ed8' }
            };
            layout = { title: 'Boxplot', yaxis: { showticklabels: false } };
            break;
        default:
            return;
    }
    Plotly.newPlot(elementId, [trace], themed({ ...layout, autosize: true, margin: { t: 40, r: 20, b: 50, l: 60 } }), { responsive: true });
}

// Fetched only when the modal opens, from all rows; the chart depends on the two columns' types
async function openPairModal(pair) {
    const { col1, col2 } = pair;
    const caption = document.getElementById('modalCaption');
    document.getElementById('modalTitle').textContent = `${col1} vs ${col2}`;
    caption.textContent = 'Loading…';
    Plotly.purge('scatterPlotDiv');
    document.getElementById('scatterModal').classList.add('active');

    const query = new URLSearchParams({ x: col1, y: col2 });
    const response = await fetch(`/reports/${encodeURIComponent(pageData.report_id)}/pair?${query}`);
    const plot = await response.json();
    if (!response.ok) {
        closeScatterModal();
        showErrorToast(plot.detail || 'Could not load this chart.');
        return;
    }

    const count = n => n.toLocaleString();
    const layout = {
        margin: { t: 20, l: 60, r: 20, b: 50 },
        xaxis: { title: col1 },
        yaxis: { title: col2 },
        showlegend: false,
    };
    let traces;

    if (plot.kind === 'points') {
        const small = plot.total > 500;
        traces = [{ x: plot.x, y: plot.y, mode: 'markers', type: 'scattergl',
                    marker: { size: small ? 5 : 8, color: '#4f46e5', opacity: small ? 0.35 : 0.6 } }];
        caption.textContent = `All ${count(plot.total)} points.`;
    } else if (plot.kind === 'density') {
        traces = [
            { x: plot.x, y: plot.y, z: plot.z, type: 'heatmap', colorscale: 'Blues', reversescale: true, hoverongaps: false,   // darker = more points
              colorbar: { title: 'Points' }, hovertemplate: '%{z} points<extra></extra>' },
            { x: plot.sparse_x, y: plot.sparse_y, mode: 'markers', type: 'scattergl',
              marker: { size: 4, color: '#dc2626', opacity: 0.7 }, hoverinfo: 'x+y' },
        ];
        const shown = plot.sparse_x.length < plot.sparse_total
            ? `${count(plot.sparse_x.length)} of the ${count(plot.sparse_total)} isolated points are drawn in red.`
            : `The ${count(plot.sparse_total)} isolated points are drawn in red.`;
        caption.textContent = `Density of all ${count(plot.total)} points (darker = more points). ${shown}`;
    } else if (plot.kind === 'crosstab') {
        traces = [{ x: plot.x, y: plot.y, z: plot.z, customdata: plot.counts, type: 'heatmap',
                    colorscale: 'Blues', reversescale: true, zmin: 0, zmax: 100, colorbar: { title: '% of row' },
                    hovertemplate: `${col1}: %{y}<br>${col2}: %{x}<br>%{z}% of the row (%{customdata} rows)<extra></extra>` }];
        layout.xaxis = { title: col2, type: 'category' };
        layout.yaxis = { title: col1, type: 'category', autorange: 'reversed' };   // most frequent row on top
        caption.textContent = `Each row shows how one ${col1} category splits across ${col2} (row percentages, all ${count(plot.total)} rows).`;
    } else {
        traces = plot.boxes.map(box => ({
            // Precomputed boxes need an explicit x position; `name` alone stacks them all at 0
            type: 'box', name: box.category, x: [box.category], q1: [box.q1], median: [box.median], q3: [box.q3],
            lowerfence: [box.lowerfence], upperfence: [box.upperfence],
            y: box.outliers.length ? [box.outliers] : undefined,
            boxpoints: 'all', jitter: 0, pointpos: 0,
            marker: { color: '#1d4ed8', symbol: 'circle-open', size: 4 }, line: { color: '#1d4ed8' },
        }));
        layout.xaxis = { title: col1, type: 'category' };
        const capped = plot.boxes.some(box => box.outliers.length < box.outliers_total);
        caption.textContent = `${col2} for each ${col1} category, ordered by median (all ${count(plot.total)} rows).`
            + (capped ? ' Categories with many outliers show a sample of them; the most extreme are always included.' : '');
    }

    Plotly.newPlot('scatterPlotDiv', traces, themed(layout), { responsive: true });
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
    const input = document.getElementById('file');
    const dropzone = input.closest('.dropzone');
    input.addEventListener('change', () => {
        const file = input.files[0];
        document.getElementById('file-name').textContent = file ? file.name : 'Drop a file here or click to choose';
        dropzone.classList.toggle('has-file', Boolean(file));
    });
    // The file input covers the drop zone, so dropping a file works natively; this only highlights it
    ['dragenter', 'dragover'].forEach(name => dropzone.addEventListener(name, () => dropzone.classList.add('is-dragover')));
    ['dragleave', 'drop'].forEach(name => dropzone.addEventListener(name, () => dropzone.classList.remove('is-dragover')));

    document.getElementById('upload-form').addEventListener('submit', () => {
        document.getElementById('submit-btn').style.display = 'none';
        document.getElementById('loading-spinner').classList.add('is-visible');
    });
}
