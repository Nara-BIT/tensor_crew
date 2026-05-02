"use client";

import React, { useEffect, useRef, useState, useCallback } from 'react';

// ─── Types ──────────────────────────────────────────────────────────────────
interface ZoneRisk {
    zone_id: string;
    risk_score: number;
    hop: number;
    severity: string;
}

interface SimulationStep {
    step: number;
    zone_id: string;
    risk_score: number;
    severity: string;
    hop_distance: number;
}

const EVENT_TYPES = [
    { value: 'rainfall',      label: 'Heavy Rainfall',         icon: '🌧️',  color: '#38bdf8' },
    { value: 'accident',      label: 'Major Accident',         icon: '💥',  color: '#f97316' },
    { value: 'public_event',  label: 'Large Public Gathering', icon: '🏟️',  color: '#a78bfa' },
    { value: 'pothole',       label: 'Pothole Cluster',        icon: '🕳️',  color: '#facc15' },
];

const ZONES = Array.from({ length: 10 }, (_, i) => `TZ-${String(i + 1).padStart(3, '0')}`);

export default function SimulatePage() {
    const [eventType, setEventType] = useState('rainfall');
    const [zone, setZone] = useState('TZ-001');
    const [intensity, setIntensity] = useState(5);
    const [simulating, setSimulating] = useState(false);
    const [steps, setSteps] = useState<SimulationStep[]>([]);
    const [zoneRisks, setZoneRisks] = useState<Map<string, number>>(new Map());
    const [elapsed, setElapsed] = useState(0);
    const timerRef = useRef<NodeJS.Timeout | null>(null);
    const stepsEndRef = useRef<HTMLDivElement>(null);

    // Auto-scroll the propagation log
    useEffect(() => {
        stepsEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }, [steps]);

    // Timer cleanup
    useEffect(() => {
        return () => { if (timerRef.current) clearInterval(timerRef.current); };
    }, []);

    const runSimulation = useCallback(async () => {
        setSimulating(true);
        setSteps([]);
        setZoneRisks(new Map());
        setElapsed(0);

        const start = Date.now();
        timerRef.current = setInterval(() => setElapsed(Date.now() - start), 100);

        try {
            const body = {
                event: {
                    event_id: `sim-${Date.now()}`,
                    event_type: eventType,
                    node_id: zone,
                    initial_risk_score: intensity / 10,
                    severity: intensity >= 9 ? 'critical' : intensity >= 7 ? 'high' : intensity >= 4 ? 'medium' : 'low',
                },
            };

            const res = await fetch('/api/v1/predict/cascade', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });

            if (!res.ok) throw new Error(`API error: ${res.status}`);

            // NDJSON streaming — read line by line
            const reader = res.body?.getReader();
            const decoder = new TextDecoder();
            let buffer = '';
            let stepCounter = 0;

            if (reader) {
                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;

                    buffer += decoder.decode(value, { stream: true });
                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        if (!line.trim()) continue;
                        try {
                            const parsed = JSON.parse(line);

                            if (parsed.affected_nodes) {
                                // Final result object — extract all affected nodes
                                const newRisks = new Map<string, number>();
                                for (const [nodeId, node] of Object.entries(parsed.affected_nodes as Record<string, any>)) {
                                    newRisks.set(nodeId, node.risk_score);
                                    stepCounter++;
                                    setSteps(prev => [...prev, {
                                        step: stepCounter,
                                        zone_id: nodeId,
                                        risk_score: node.risk_score,
                                        severity: node.severity,
                                        hop_distance: node.hop_distance,
                                    }]);
                                    // Stagger updates for animation effect
                                    await new Promise(r => setTimeout(r, 120));
                                }
                                setZoneRisks(prev => {
                                    const merged = new Map(prev);
                                    newRisks.forEach((v, k) => merged.set(k, Math.max(merged.get(k) || 0, v)));
                                    return merged;
                                });
                            } else if (parsed.zone_id) {
                                // Streaming step
                                stepCounter++;
                                const step: SimulationStep = {
                                    step: stepCounter,
                                    zone_id: parsed.zone_id || parsed.node_id,
                                    risk_score: parsed.risk_score,
                                    severity: parsed.severity,
                                    hop_distance: parsed.hop_distance || 0,
                                };
                                setSteps(prev => [...prev, step]);
                                setZoneRisks(prev => {
                                    const m = new Map(prev);
                                    m.set(step.zone_id, Math.max(m.get(step.zone_id) || 0, step.risk_score));
                                    return m;
                                });
                            }
                        } catch { /* skip malformed lines */ }
                    }
                }
            }
        } catch (err) {
            console.error('Simulation failed', err);
        } finally {
            if (timerRef.current) clearInterval(timerRef.current);
            setSimulating(false);
        }
    }, [eventType, zone, intensity]);

    const selectedEvent = EVENT_TYPES.find(e => e.value === eventType)!;
    const maxRisk = Math.max(...Array.from(zoneRisks.values()), 0);

    return (
        <div style={styles.page}>
            {/* ── Animated Background Particles ── */}
            <div style={styles.bgParticles} />

            <div style={styles.container}>
                {/* ── Left Panel: Controls ── */}
                <div style={styles.controlPanel}>
                    <h1 style={styles.title}>
                        <span style={styles.titleIcon}>⚡</span>
                        Cascade Simulator
                    </h1>
                    <p style={styles.subtitle}>
                        Trigger synthetic disruption events and watch cascading infrastructure failure propagate across the urban graph in real time.
                    </p>

                    {/* Event Type Selector */}
                    <label style={styles.label}>Event Type</label>
                    <div style={styles.eventGrid}>
                        {EVENT_TYPES.map(ev => (
                            <button
                                key={ev.value}
                                onClick={() => setEventType(ev.value)}
                                style={{
                                    ...styles.eventBtn,
                                    borderColor: eventType === ev.value ? ev.color : 'rgba(255,255,255,0.08)',
                                    background: eventType === ev.value ? `${ev.color}15` : 'rgba(255,255,255,0.03)',
                                    boxShadow: eventType === ev.value ? `0 0 20px ${ev.color}30` : 'none',
                                }}
                            >
                                <span style={{ fontSize: '1.5rem' }}>{ev.icon}</span>
                                <span style={{ fontSize: '0.75rem', fontWeight: 600, color: eventType === ev.value ? ev.color : '#94a3b8' }}>
                                    {ev.label}
                                </span>
                            </button>
                        ))}
                    </div>

                    {/* Zone Selector */}
                    <label style={styles.label}>Affected Zone</label>
                    <select style={styles.select} value={zone} onChange={e => setZone(e.target.value)}>
                        {ZONES.map(z => <option key={z} value={z}>{z}</option>)}
                    </select>

                    {/* Intensity Slider */}
                    <label style={styles.label}>
                        Intensity: <span style={{ color: intensity >= 8 ? '#ef4444' : intensity >= 5 ? '#f97316' : '#10b981', fontWeight: 800 }}>{intensity}/10</span>
                    </label>
                    <input
                        type="range"
                        min={1} max={10} step={1}
                        value={intensity}
                        onChange={e => setIntensity(Number(e.target.value))}
                        style={styles.slider}
                    />
                    <div style={styles.sliderLabels}>
                        <span>Minor</span><span>Moderate</span><span>Catastrophic</span>
                    </div>

                    {/* Simulate Button */}
                    <button
                        onClick={runSimulation}
                        disabled={simulating}
                        style={{
                            ...styles.simulateBtn,
                            opacity: simulating ? 0.6 : 1,
                            cursor: simulating ? 'not-allowed' : 'pointer',
                        }}
                    >
                        {simulating ? (
                            <><span style={styles.spinner} /> Simulating…</>
                        ) : (
                            <>🚀 Launch Simulation</>
                        )}
                    </button>

                    {simulating && (
                        <div style={styles.elapsed}>
                            ⏱ {(elapsed / 1000).toFixed(1)}s elapsed
                        </div>
                    )}
                </div>

                {/* ── Right Panel: Live Results ── */}
                <div style={styles.resultPanel}>
                    {/* Summary Stats */}
                    <div style={styles.summaryBar}>
                        <div style={styles.summaryCard}>
                            <div style={styles.summaryLabel}>Affected Nodes</div>
                            <div style={styles.summaryValue}>{zoneRisks.size}</div>
                        </div>
                        <div style={styles.summaryCard}>
                            <div style={styles.summaryLabel}>Peak Risk</div>
                            <div style={{ ...styles.summaryValue, color: maxRisk >= 0.8 ? '#ef4444' : maxRisk >= 0.5 ? '#f97316' : '#10b981' }}>
                                {maxRisk.toFixed(3)}
                            </div>
                        </div>
                        <div style={styles.summaryCard}>
                            <div style={styles.summaryLabel}>Steps</div>
                            <div style={styles.summaryValue}>{steps.length}</div>
                        </div>
                    </div>

                    {/* Zone Risk Heatmap */}
                    <div style={styles.sectionTitle}>Zone Risk Heatmap</div>
                    <div style={styles.heatmapGrid}>
                        {ZONES.map(z => {
                            const risk = zoneRisks.get(z) || 0;
                            return (
                                <div key={z} style={{
                                    ...styles.heatCell,
                                    background: risk > 0
                                        ? `rgba(239, 68, 68, ${Math.min(risk, 1)})`
                                        : 'rgba(255,255,255,0.03)',
                                    borderColor: z === zone ? '#60a5fa' : 'rgba(255,255,255,0.06)',
                                    boxShadow: risk > 0.7 ? `0 0 20px rgba(239, 68, 68, ${risk * 0.5})` : 'none',
                                    transform: risk > 0.7 ? 'scale(1.05)' : 'scale(1)',
                                }}>
                                    <div style={{ fontSize: '0.7rem', color: '#94a3b8' }}>{z}</div>
                                    <div style={{ fontSize: '1.25rem', fontWeight: 800, color: risk > 0.5 ? '#fff' : '#e2e8f0' }}>
                                        {risk > 0 ? risk.toFixed(2) : '—'}
                                    </div>
                                </div>
                            );
                        })}
                    </div>

                    {/* Propagation Feed */}
                    <div style={styles.sectionTitle}>Propagation Feed</div>
                    <div style={styles.feedContainer}>
                        {steps.length === 0 && !simulating && (
                            <div style={styles.emptyFeed}>
                                Launch a simulation to see cascade propagation steps appear here in real time.
                            </div>
                        )}
                        {steps.map((s, i) => (
                            <div key={i} style={{
                                ...styles.feedItem,
                                borderLeftColor: s.severity === 'critical' ? '#ef4444' : s.severity === 'high' ? '#f97316' : s.severity === 'medium' ? '#facc15' : '#10b981',
                                animation: 'fadeSlideIn 0.3s ease-out',
                            }}>
                                <div style={styles.feedStep}>#{s.step}</div>
                                <div style={styles.feedZone}>{s.zone_id}</div>
                                <div style={{
                                    ...styles.feedBadge,
                                    background: s.severity === 'critical' ? '#ef4444' : s.severity === 'high' ? '#f97316' : s.severity === 'medium' ? '#facc15' : '#10b981',
                                    color: s.severity === 'medium' ? '#000' : '#fff',
                                }}>
                                    {s.severity.toUpperCase()}
                                </div>
                                <div style={styles.feedScore}>{s.risk_score.toFixed(4)}</div>
                                <div style={styles.feedHop}>hop {s.hop_distance}</div>
                            </div>
                        ))}
                        <div ref={stepsEndRef} />
                    </div>
                </div>
            </div>

            {/* CSS keyframes for animation */}
            <style>{`
                @keyframes fadeSlideIn {
                    from { opacity: 0; transform: translateY(8px); }
                    to   { opacity: 1; transform: translateY(0); }
                }
                @keyframes spin {
                    to { transform: rotate(360deg); }
                }
                @keyframes pulse {
                    0%, 100% { opacity: 0.4; }
                    50% { opacity: 0.8; }
                }
            `}</style>
        </div>
    );
}

// ─── Styles ─────────────────────────────────────────────────────────────────
const styles: Record<string, React.CSSProperties> = {
    page: {
        minHeight: '100vh',
        background: 'linear-gradient(160deg, #020617 0%, #0f172a 40%, #1e1b4b 100%)',
        fontFamily: "'Inter', sans-serif",
        position: 'relative',
        overflow: 'hidden',
    },
    bgParticles: {
        position: 'absolute', inset: 0,
        background: 'radial-gradient(circle at 20% 80%, rgba(99,102,241,0.08) 0%, transparent 50%), radial-gradient(circle at 80% 20%, rgba(56,189,248,0.06) 0%, transparent 50%)',
        pointerEvents: 'none',
    },
    container: {
        display: 'grid',
        gridTemplateColumns: '380px 1fr',
        gap: '2rem',
        padding: '2rem',
        maxWidth: '1600px',
        margin: '0 auto',
        position: 'relative',
        zIndex: 1,
        minHeight: '100vh',
    },
    controlPanel: {
        background: 'rgba(15, 23, 42, 0.8)',
        backdropFilter: 'blur(20px)',
        border: '1px solid rgba(255,255,255,0.06)',
        borderRadius: '24px',
        padding: '2rem',
        display: 'flex',
        flexDirection: 'column',
        gap: '1.25rem',
        alignSelf: 'start',
        position: 'sticky',
        top: '2rem',
    },
    title: {
        fontSize: '1.75rem',
        fontWeight: 800,
        color: '#f8fafc',
        display: 'flex',
        alignItems: 'center',
        gap: '0.75rem',
        margin: 0,
        letterSpacing: '-0.02em',
    },
    titleIcon: { fontSize: '2rem' },
    subtitle: {
        color: '#64748b',
        fontSize: '0.875rem',
        lineHeight: 1.5,
        margin: '0 0 0.5rem 0',
    },
    label: {
        color: '#94a3b8',
        fontSize: '0.75rem',
        fontWeight: 700,
        textTransform: 'uppercase',
        letterSpacing: '0.08em',
    },
    eventGrid: {
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: '0.75rem',
    },
    eventBtn: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        gap: '0.5rem',
        padding: '1rem 0.5rem',
        borderRadius: '16px',
        border: '1.5px solid',
        cursor: 'pointer',
        transition: 'all 0.2s ease',
    },
    select: {
        background: 'rgba(0,0,0,0.3)',
        color: '#f8fafc',
        border: '1px solid rgba(255,255,255,0.1)',
        padding: '0.75rem 1rem',
        borderRadius: '12px',
        fontSize: '0.875rem',
        outline: 'none',
        cursor: 'pointer',
    },
    slider: {
        width: '100%',
        cursor: 'pointer',
        accentColor: '#6366f1',
    },
    sliderLabels: {
        display: 'flex',
        justifyContent: 'space-between',
        fontSize: '0.7rem',
        color: '#475569',
        marginTop: '-0.5rem',
    },
    simulateBtn: {
        background: 'linear-gradient(135deg, #6366f1 0%, #8b5cf6 50%, #a855f7 100%)',
        color: '#fff',
        border: 'none',
        padding: '1rem',
        borderRadius: '16px',
        fontSize: '1.125rem',
        fontWeight: 700,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '0.75rem',
        boxShadow: '0 10px 30px -5px rgba(99,102,241,0.4)',
        transition: 'all 0.2s ease',
        marginTop: '0.5rem',
    },
    spinner: {
        width: '18px',
        height: '18px',
        border: '2.5px solid rgba(255,255,255,0.3)',
        borderTopColor: '#fff',
        borderRadius: '50%',
        display: 'inline-block',
        animation: 'spin 0.8s linear infinite',
    },
    elapsed: {
        textAlign: 'center',
        color: '#64748b',
        fontSize: '0.8rem',
        animation: 'pulse 1.5s ease-in-out infinite',
    },
    resultPanel: {
        display: 'flex',
        flexDirection: 'column',
        gap: '1.5rem',
    },
    summaryBar: {
        display: 'grid',
        gridTemplateColumns: 'repeat(3, 1fr)',
        gap: '1rem',
    },
    summaryCard: {
        background: 'rgba(15, 23, 42, 0.7)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255,255,255,0.06)',
        borderRadius: '20px',
        padding: '1.5rem',
        textAlign: 'center',
    },
    summaryLabel: {
        fontSize: '0.75rem',
        color: '#64748b',
        fontWeight: 700,
        textTransform: 'uppercase',
        letterSpacing: '0.06em',
        marginBottom: '0.5rem',
    },
    summaryValue: {
        fontSize: '2.5rem',
        fontWeight: 800,
        color: '#f8fafc',
        lineHeight: 1,
    },
    sectionTitle: {
        fontSize: '1rem',
        fontWeight: 700,
        color: '#e2e8f0',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
        paddingBottom: '0.75rem',
    },
    heatmapGrid: {
        display: 'grid',
        gridTemplateColumns: 'repeat(5, 1fr)',
        gap: '0.75rem',
    },
    heatCell: {
        borderRadius: '16px',
        padding: '1rem',
        textAlign: 'center',
        border: '1.5px solid',
        transition: 'all 0.4s ease',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.25rem',
    },
    feedContainer: {
        background: 'rgba(15, 23, 42, 0.6)',
        border: '1px solid rgba(255,255,255,0.06)',
        borderRadius: '16px',
        padding: '1rem',
        maxHeight: '400px',
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.5rem',
    },
    emptyFeed: {
        color: '#475569',
        textAlign: 'center',
        padding: '3rem 1rem',
        fontSize: '0.875rem',
    },
    feedItem: {
        display: 'flex',
        alignItems: 'center',
        gap: '1rem',
        padding: '0.75rem 1rem',
        borderLeft: '3px solid',
        background: 'rgba(255,255,255,0.02)',
        borderRadius: '0 12px 12px 0',
    },
    feedStep: {
        color: '#475569',
        fontSize: '0.75rem',
        fontWeight: 700,
        minWidth: '2.5rem',
    },
    feedZone: {
        color: '#e2e8f0',
        fontSize: '0.875rem',
        fontWeight: 600,
        minWidth: '5rem',
    },
    feedBadge: {
        padding: '2px 8px',
        borderRadius: '6px',
        fontSize: '0.65rem',
        fontWeight: 800,
        letterSpacing: '0.05em',
    },
    feedScore: {
        color: '#94a3b8',
        fontSize: '0.8rem',
        fontFamily: 'monospace',
        marginLeft: 'auto',
    },
    feedHop: {
        color: '#475569',
        fontSize: '0.7rem',
    },
};
