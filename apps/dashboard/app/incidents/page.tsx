"use client";

import React, { useEffect, useState, useMemo } from 'react';
import type { components } from '../../../types/api';
import { useIncidentStore } from '../../store/incidentStore';

type IncidentRead = components['schemas']['IncidentRead'];

export default function IncidentsPage() {
    const [incidents, setIncidents] = useState<IncidentRead[]>([]);
    const [loading, setLoading] = useState(true);
    
    // Filters
    const [statusFilter, setStatusFilter] = useState('ALL');
    const [zoneFilter, setZoneFilter] = useState('ALL');
    const [minSeverity, setMinSeverity] = useState(0.0);
    
    // Sorting
    const [sortField, setSortField] = useState<'id' | 'created_at' | 'severity'>('created_at');
    const [sortDesc, setSortDesc] = useState(true);

    const { selectedIncidentId, setSelectedIncidentId } = useIncidentStore();

    const fetchIncidents = async () => {
        try {
            const res = await fetch('/api/v1/incidents?size=500');
            if (res.ok) {
                const data = await res.json();
                setIncidents(data.items || []);
            }
        } catch (e) {
            console.error('Failed to fetch incidents', e);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchIncidents();
        const interval = setInterval(fetchIncidents, 15000);
        return () => clearInterval(interval);
    }, []);

    const handleAssign = async (id: number) => {
        // Here we'd actually call the assign API
        alert(`Assigned crew to incident #${id}`);
    };

    const toggleSort = (field: typeof sortField) => {
        if (sortField === field) {
            setSortDesc(!sortDesc);
        } else {
            setSortField(field);
            setSortDesc(true);
        }
    };

    const filtered = useMemo(() => {
        return incidents.filter(inc => {
            if (statusFilter !== 'ALL' && inc.status.toLowerCase() !== statusFilter.toLowerCase()) return false;
            if (zoneFilter !== 'ALL' && inc.zone_id !== zoneFilter) return false;
            if (inc.severity < minSeverity) return false;
            return true;
        }).sort((a, b) => {
            let valA = a[sortField];
            let valB = b[sortField];
            
            if (sortField === 'created_at') {
                valA = new Date(a.created_at).getTime();
                valB = new Date(b.created_at).getTime();
            }

            if (valA < valB) return sortDesc ? 1 : -1;
            if (valA > valB) return sortDesc ? -1 : 1;
            return 0;
        });
    }, [incidents, statusFilter, zoneFilter, minSeverity, sortField, sortDesc]);

    // Stats calculations
    const activeCount = incidents.filter(i => i.status !== 'resolved').length;
    const criticalCount = incidents.filter(i => i.status !== 'resolved' && i.severity >= 0.8).length;
    
    const resolved = incidents.filter(i => i.status === 'resolved' && i.resolved_at);
    let avgResolutionTime = 0;
    if (resolved.length > 0) {
        const total = resolved.reduce((acc, i) => {
            const time = new Date(i.resolved_at!).getTime() - new Date(i.created_at).getTime();
            return acc + time;
        }, 0);
        avgResolutionTime = total / resolved.length / (1000 * 60 * 60); // hours
    }

    const uniqueZones = Array.from(new Set(incidents.map(i => i.zone_id).filter(Boolean)));

    return (
        <div style={styles.container}>
            <h1 style={styles.title}>Incident Management Log</h1>

            {/* Stats Bar */}
            <div style={styles.statsBar}>
                <div style={styles.statCard}>
                    <div style={styles.statLabel}>Total Active</div>
                    <div style={styles.statValue}>{activeCount}</div>
                </div>
                <div style={styles.statCard}>
                    <div style={styles.statLabel}>Critical Risk (Sev {'>='} 0.8)</div>
                    <div style={{...styles.statValue, color: '#ef4444'}}>{criticalCount}</div>
                </div>
                <div style={styles.statCard}>
                    <div style={styles.statLabel}>Avg Resolution Time</div>
                    <div style={{...styles.statValue, color: '#10b981'}}>
                        {avgResolutionTime > 0 ? `${avgResolutionTime.toFixed(1)} hrs` : 'N/A'}
                    </div>
                </div>
            </div>

            {/* Filters */}
            <div style={styles.filterBar}>
                <select style={styles.select} value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
                    <option value="ALL">All Statuses</option>
                    <option value="OPEN">Open</option>
                    <option value="IN_PROGRESS">In Progress</option>
                    <option value="RESOLVED">Resolved</option>
                </select>
                <select style={styles.select} value={zoneFilter} onChange={e => setZoneFilter(e.target.value)}>
                    <option value="ALL">All Zones</option>
                    {uniqueZones.map(z => <option key={String(z)} value={String(z)}>{String(z)}</option>)}
                </select>
                <div style={styles.sliderContainer}>
                    <label style={styles.sliderLabel}>Min Severity: <span style={{color: '#fff', fontWeight: 'bold'}}>{minSeverity.toFixed(1)}</span></label>
                    <input 
                        type="range" 
                        min="0" max="1" step="0.1" 
                        value={minSeverity} 
                        onChange={e => setMinSeverity(parseFloat(e.target.value))}
                        style={{cursor: 'pointer'}}
                    />
                </div>
            </div>

            {/* Table */}
            <div style={styles.tableContainer}>
                <table style={styles.table}>
                    <thead>
                        <tr>
                            <th style={styles.th} onClick={() => toggleSort('id')}>
                                ID {sortField === 'id' && (sortDesc ? '↓' : '↑')}
                            </th>
                            <th style={styles.th}>Type</th>
                            <th style={styles.th}>Zone</th>
                            <th style={styles.th} onClick={() => toggleSort('severity')}>
                                Severity {sortField === 'severity' && (sortDesc ? '↓' : '↑')}
                            </th>
                            <th style={styles.th} onClick={() => toggleSort('created_at')}>
                                Reported {sortField === 'created_at' && (sortDesc ? '↓' : '↑')}
                            </th>
                            <th style={styles.th}>Status</th>
                            <th style={styles.th}>Action</th>
                        </tr>
                    </thead>
                    <tbody>
                        {filtered.map(inc => (
                            <tr 
                                key={inc.id} 
                                style={{
                                    ...styles.tr, 
                                    backgroundColor: selectedIncidentId === inc.id ? 'rgba(99, 102, 241, 0.15)' : 'transparent',
                                    borderLeft: selectedIncidentId === inc.id ? '4px solid #818cf8' : '4px solid transparent'
                                }}
                                onClick={() => setSelectedIncidentId(inc.id)}
                            >
                                <td style={styles.td}>#{inc.id}</td>
                                <td style={styles.td}>{inc.type}</td>
                                <td style={styles.td}>{inc.zone_id || 'Unknown'}</td>
                                <td style={styles.td}>
                                    <span style={getSeverityBadge(inc.severity)}>
                                        {inc.severity.toFixed(2)}
                                    </span>
                                </td>
                                <td style={styles.td}>{new Date(inc.created_at).toLocaleString()}</td>
                                <td style={styles.td}>
                                    <span style={getStatusBadge(inc.status)}>
                                        {inc.status.replace('_', ' ')}
                                    </span>
                                </td>
                                <td style={styles.td}>
                                    {inc.status !== 'resolved' && (
                                        <button 
                                            style={styles.actionBtn}
                                            onClick={(e) => { e.stopPropagation(); handleAssign(inc.id); }}
                                        >
                                            Assign
                                        </button>
                                    )}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {filtered.length === 0 && !loading && (
                    <div style={styles.emptyState}>No incidents match the current filters.</div>
                )}
            </div>
        </div>
    );
}

function getSeverityBadge(sev: number): React.CSSProperties {
    let bg = '#10b981'; // Green
    let color = '#fff';
    if (sev >= 0.4) { bg = '#facc15'; color = '#000'; } // Yellow
    if (sev >= 0.7) { bg = '#f97316'; color = '#fff'; } // Orange
    if (sev >= 0.9) { bg = '#ef4444'; color = '#fff'; } // Red
    
    return {
        padding: '4px 8px',
        borderRadius: '12px',
        background: bg,
        color: color,
        fontWeight: 700,
        fontSize: '0.75rem',
        boxShadow: '0 2px 4px rgba(0,0,0,0.2)'
    };
}

function getStatusBadge(status: string): React.CSSProperties {
    const s = status.toLowerCase();
    let bg = '#475569';
    let color = '#fff';
    
    if (s === 'open') { bg = 'rgba(239, 68, 68, 0.15)'; color = '#f87171'; }
    if (s === 'in_progress') { bg = 'rgba(245, 158, 11, 0.15)'; color = '#fbbf24'; }
    if (s === 'resolved') { bg = 'rgba(16, 185, 129, 0.15)'; color = '#34d399'; }

    return {
        padding: '4px 10px',
        borderRadius: '8px',
        background: bg,
        color: color,
        fontWeight: 700,
        fontSize: '0.75rem',
        textTransform: 'uppercase',
        border: `1px solid ${color}40`
    };
}

const styles: Record<string, React.CSSProperties> = {
    container: {
        minHeight: '100vh',
        background: '#0f172a', // Deep slate
        color: '#f8fafc',
        padding: '2.5rem',
        fontFamily: "'Inter', sans-serif"
    },
    title: {
        fontSize: '2.25rem',
        fontWeight: 800,
        marginBottom: '2rem',
        background: 'linear-gradient(90deg, #38bdf8 0%, #818cf8 100%)',
        WebkitBackgroundClip: 'text',
        WebkitTextFillColor: 'transparent',
        letterSpacing: '-0.02em'
    },
    statsBar: {
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))',
        gap: '1.5rem',
        marginBottom: '2.5rem'
    },
    statCard: {
        background: 'rgba(30, 41, 59, 0.7)',
        backdropFilter: 'blur(12px)',
        border: '1px solid rgba(255, 255, 255, 0.05)',
        padding: '1.75rem',
        borderRadius: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.5rem',
        boxShadow: '0 10px 25px -5px rgba(0, 0, 0, 0.2)'
    },
    statLabel: {
        fontSize: '0.875rem',
        color: '#94a3b8',
        fontWeight: 600,
        textTransform: 'uppercase',
        letterSpacing: '0.05em'
    },
    statValue: {
        fontSize: '3rem',
        fontWeight: 800,
        color: '#f8fafc',
        lineHeight: 1
    },
    filterBar: {
        display: 'flex',
        gap: '1rem',
        marginBottom: '1.5rem',
        background: 'rgba(30, 41, 59, 0.5)',
        padding: '1.25rem',
        borderRadius: '16px',
        border: '1px solid rgba(255, 255, 255, 0.05)',
        alignItems: 'center',
        flexWrap: 'wrap'
    },
    select: {
        background: '#0f172a',
        color: '#f8fafc',
        border: '1px solid #334155',
        padding: '0.6rem 1.25rem',
        borderRadius: '10px',
        fontSize: '0.875rem',
        outline: 'none',
        cursor: 'pointer',
        fontWeight: 500,
        transition: 'border-color 0.2s'
    },
    sliderContainer: {
        display: 'flex',
        alignItems: 'center',
        gap: '1rem',
        marginLeft: 'auto',
        background: '#0f172a',
        padding: '0.5rem 1.25rem',
        borderRadius: '10px',
        border: '1px solid #334155'
    },
    sliderLabel: {
        fontSize: '0.875rem',
        color: '#94a3b8'
    },
    tableContainer: {
        background: 'rgba(30, 41, 59, 0.7)',
        borderRadius: '20px',
        border: '1px solid rgba(255, 255, 255, 0.05)',
        overflow: 'hidden',
        boxShadow: '0 20px 40px -10px rgba(0, 0, 0, 0.3)'
    },
    table: {
        width: '100%',
        borderCollapse: 'collapse',
        textAlign: 'left'
    },
    th: {
        padding: '1.25rem 1rem',
        fontSize: '0.75rem',
        fontWeight: 700,
        color: '#94a3b8',
        textTransform: 'uppercase',
        letterSpacing: '0.05em',
        borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
        cursor: 'pointer',
        userSelect: 'none',
        transition: 'color 0.2s'
    },
    tr: {
        borderBottom: '1px solid rgba(255, 255, 255, 0.03)',
        cursor: 'pointer',
        transition: 'all 0.2s ease'
    },
    td: {
        padding: '1.25rem 1rem',
        fontSize: '0.875rem',
        color: '#e2e8f0',
        whiteSpace: 'nowrap',
        fontWeight: 500
    },
    actionBtn: {
        background: 'linear-gradient(90deg, #6366f1 0%, #8b5cf6 100%)',
        color: 'white',
        border: 'none',
        padding: '0.5rem 1.25rem',
        borderRadius: '8px',
        fontWeight: 600,
        fontSize: '0.75rem',
        cursor: 'pointer',
        transition: 'transform 0.1s ease, box-shadow 0.2s ease',
        boxShadow: '0 4px 6px -1px rgba(99, 102, 241, 0.3)'
    },
    emptyState: {
        padding: '4rem',
        textAlign: 'center',
        color: '#64748b',
        fontSize: '1.125rem',
        fontWeight: 500
    }
};
