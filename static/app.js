let grids = { official: null, hidden: null, emptyState: null };
let corrInfo = null;
let _heatmapPlotted = false;

function initDOM() {
    grids.official = document.getElementById('official-columns');
    grids.hidden = document.getElementById('hidden-columns');
    grids.emptyState = grids.hidden?.querySelector('.hidden-columns-empty');
}

window.initResults = function(serverCorrInfo) {
    corrInfo = typeof serverCorrInfo === 'string' ? JSON.parse(serverCorrInfo || '{}') : serverCorrInfo;
    initDOM();
    
    // Mover automaticamente colunas Identifier para a gaveta de escondidos
    if (grids.official && grids.hidden) {
        const hiddenCards = grids.official.querySelectorAll('.col-card.is-hidden-column');
        hiddenCards.forEach(card => grids.hidden.appendChild(card));
    }
    
    updateHiddenEmptyState();
};

window.initColumnDetail = function(plot, boxplotPlot, columnName) {
    renderColumnPlot(plot, 'colChart', columnName);
    if (boxplotPlot && boxplotPlot.type !== 'none') {
        renderColumnPlot(boxplotPlot, 'boxplotChart', columnName);
    }
};

document.addEventListener('click', event => {
    if (!event.target.closest('.type-menu-dropdown') && !event.target.closest('.type-dropdown-toggle')) {
        document.querySelectorAll('.type-menu-dropdown').forEach(m => m.style.display = 'none');
    }

    const actionBtn = event.target.closest('[data-hide-column], [data-restore-column]');
    if (actionBtn) {
        const isHiding = actionBtn.hasAttribute('data-hide-column');
        const card = actionBtn.closest('[data-column-card]');
        if (card && grids.official && grids.hidden) {
            toggleCardState(card, isHiding);
            (isHiding ? grids.hidden : grids.official).appendChild(card);
            updateHiddenEmptyState();
        }
    }

    const modal = document.getElementById('scatterModal');
    if (modal && event.target === modal) {
        closeScatterModal();
    }
});

document.addEventListener('DOMContentLoaded', () => {
    initTheme();
});


function toggleCardState(card, isHiding) {
    const colName = card.getAttribute('data-column-name') || '';
    const isId = card.getAttribute('data-is-identifier') === 'true';
    
    card.classList.toggle('is-hidden-column', isHiding);
    
    const note = card.querySelector('.column-note');
    if (note) note.textContent = isHiding 
        ? 'This card has been hidden from the official area. You can restore it at any time.' 
        : (isId ? 'Possible ID column detected. You can hide this card if it is not useful.' : 'Click to view detailed analysis and additional metrics.');

    const actionBtn = card.querySelector(isHiding ? '[data-hide-column]' : '[data-restore-column]');
    if (actionBtn) {
        actionBtn.removeAttribute(isHiding ? 'data-hide-column' : 'data-restore-column');
        actionBtn.setAttribute(isHiding ? 'data-restore-column' : 'data-hide-column', colName);
        actionBtn.textContent = isHiding ? 'Restore to official insights' : 'Hide insights';
    }

    const detailLink = card.querySelector('.column-footer a');
    if (detailLink) detailLink.style.display = isHiding ? 'none' : '';
}

function updateHiddenEmptyState() {
    if (!grids.hidden) return;
    const hiddenCardsCount = grids.hidden.querySelectorAll('.col-card.is-hidden-column').length;
    if (grids.emptyState) grids.emptyState.style.display = hiddenCardsCount === 0 ? 'block' : 'none';
    renderGlobalHeatmap();
}

function toggleTypeMenu(event, colName) {
    event.stopPropagation();
    document.querySelectorAll('.type-menu-dropdown').forEach(menu => {
        if (menu.id !== `menu-${colName}`) menu.style.display = 'none';
    });
    const menu = document.getElementById(`menu-${colName}`);
    if (menu) menu.style.display = menu.style.display === 'block' ? 'none' : 'block';
}

function showErrorToast(message) {
    let toast = document.getElementById('error-toast');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'error-toast';
        toast.className = 'toast-notification';
        document.body.appendChild(toast);
    }
    toast.innerText = message;
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 4000);
}

function renderGlobalHeatmap() {
    const container = document.getElementById('globalCorr');
    if (!container || !corrInfo?.columns || !corrInfo?.matrix) return;
    if (!grids.official) initDOM();

    const visibleNames = Array.from(grids.official.querySelectorAll('[data-column-card]'))
        .map(card => card.getAttribute('data-column-name'));
    const visibleCols = corrInfo.columns.filter(col => visibleNames.includes(col));

    if (visibleCols.length < 2) {
        container.innerHTML = '<div style="padding:18px;color:#666">Need at least two numeric columns visible to render correlation matrix.</div>';
        return;
    }

    const indices = visibleCols.map(c => corrInfo.columns.indexOf(c));
    const zData = indices.map(i => indices.map(j => Number(corrInfo.matrix[i]?.[j]) || 0.0));

    const dataHeat = [{ z: zData, x: visibleCols, y: visibleCols, type: 'heatmap', colorscale: 'RdBu', zmin: -1, zmax: 1 }];
    
    const layoutHeat = { 
        title: 'Pearson Correlation Matrix', 
        autosize: true, 
        height: 520,
        paper_bgcolor: '#ffffff',
        plot_bgcolor: '#ffffff',
        font: { color: '#0f172a' }
    };

    if (window.Plotly) {
        Plotly[_heatmapPlotted ? 'react' : 'newPlot']('globalCorr', dataHeat, layoutHeat);
        _heatmapPlotted = true;
    } else {
        setTimeout(renderGlobalHeatmap, 200);
    }
}

function renderColumnPlot(plot, elementId, columnName) {
    if (!document.getElementById(elementId) || !plot?.type) return;
    if (!window.Plotly) return setTimeout(() => renderColumnPlot(plot, elementId, columnName), 150);

    let trace, layout;

    switch (plot.type) {
        case 'histogram_binned':
            trace = { x: plot.x || [], y: plot.y || [], type: 'bar', text: plot.customdata || [], hovertemplate: '%{text}<extra></extra>', marker: { color: '#2b8cbe' } };
            layout = { title: `Histogram - ${columnName}`, autosize: true, xaxis: { title: columnName }, yaxis: { title: 'Frequency' }, bargap: 0 };
            break;
        case 'bar':
            trace = { x: plot.labels || [], y: plot.values || [], type: 'bar', marker: { color: '#fdae61' } };
            layout = { title: `Count per category - ${columnName}`, autosize: true, xaxis: { title: columnName }, yaxis: { title: 'Count' } };
            break;
        case 'pie':
            trace = { labels: plot.labels || [], values: plot.values || [], type: 'pie' };
            layout = { title: `Distribution - ${columnName}`, autosize: true };
            break;
        case 'boxplot_precomputed':
            trace = {
                type: 'box', name: columnName, q1: [plot.q1], median: [plot.median], q3: [plot.q3], lowerfence: [plot.lowerfence], upperfence: [plot.upperfence],
                x: plot.outliers && plot.outliers.length > 0 ? [plot.outliers] : undefined,
                orientation: 'h', boxpoints: 'all', jitter: 0, pointpos: 0, marker: { color: '#1d4ed8', symbol: 'circle-open' }, line: { color: '#1d4ed8' }
            };
            layout = { title: `Boxplot - ${columnName}`, autosize: true};
            break;
        default: return; 
    }

    layout.paper_bgcolor = '#ffffff';
    layout.plot_bgcolor = '#ffffff';
    layout.font = { color: '#0f172a' };

    Plotly.newPlot(elementId, [trace], layout);
}

function openScatterModal(col1, col2, xData, yData) {
    document.getElementById('modalTitle').innerText = `${col1} vs ${col2}`;
    const trace = { x: xData, y: yData, mode: 'markers', type: 'scatter', marker: { size: 8, color: '#4f46e5', opacity: 0.6, line: { width: 1, color: '#312e81' } } };
    
    const layout = { 
        margin: { t: 20, l: 50, r: 20, b: 40 }, 
        xaxis: { title: col1, gridcolor: '#f1f5f9' }, 
        yaxis: { title: col2, gridcolor: '#f1f5f9' }, 
        plot_bgcolor: '#ffffff', 
        paper_bgcolor: '#ffffff',
        font: { color: '#0f172a' }
    };

    Plotly.newPlot('scatterPlotDiv', [trace], layout, {responsive: true});
    document.getElementById('scatterModal').classList.add('active');
}

function closeScatterModal() {
    document.getElementById('scatterModal').classList.remove('active');
}


function initTheme() {
    const savedTheme = localStorage.getItem('theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const isDark = savedTheme === 'dark' || (!savedTheme && prefersDark);
    
    document.body.classList.toggle('dark-theme', isDark);
    const btn = document.getElementById('theme-toggle');
    if (btn) btn.innerHTML = isDark ? 'Toggle Light Mode' : 'Toggle Dark Mode';
}

function toggleTheme() {
    const isDark = document.body.classList.toggle('dark-theme');
    localStorage.setItem('theme', isDark ? 'dark' : 'light');
    
    const btn = document.getElementById('theme-toggle');
    if (btn) btn.innerHTML = isDark ? 'Toggle Light Mode' : 'Toggle Dark Mode';
}

// Backend interaction for changing column type
async function changeColumnType(reportId, colName, newType) {
    const formData = new FormData();
    formData.append('column_name', colName);
    formData.append('new_type', newType);

    try {
        const response = await fetch(`/update_column_type/${reportId}`, { method: 'POST', body: formData });
        if (response.ok) {
            window.location.href = `/reports/${reportId}`; 
        } else {
            const errorData = await response.json();
            showErrorToast(errorData.detail || "Error updating column type.");
        }
    } catch (error) {
        console.error("Error:", error);
        showErrorToast("Failed to connect to the server.");
    }
}