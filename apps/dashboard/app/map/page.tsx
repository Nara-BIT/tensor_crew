"use client";

import React, { useEffect, useRef, useState } from 'react';
import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import type { components } from '../../types/api';
import { useIncidentStore } from '../../store/incidentStore';

type IncidentRead = components['schemas']['IncidentRead'];

export default function DashboardMap() {
    const mapContainer = useRef<HTMLDivElement>(null);
    const map = useRef<maplibregl.Map | null>(null);
    const [incidents, setIncidents] = useState<IncidentRead[]>([]);
    
    const { selectedIncidentId } = useIncidentStore();
    
    useEffect(() => {
        if (map.current) return;
        
        // Use a free Carto Dark Matter style that doesn't require a token
        map.current = new maplibregl.Map({
            container: mapContainer.current!,
            style: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
            center: [-74.0060, 40.7128], // Default to NYC coordinates
            zoom: 12,
            pitch: 45,
            bearing: -17.6,
            antialias: true
        });

        map.current.on('load', () => {
            if (!map.current) return;

            // 1. Heatmap Zones Layer (Choropleth)
            map.current.addSource('cascade-zones', {
                type: 'geojson',
                data: { type: 'FeatureCollection', features: [] }
            });
            
            map.current.addLayer({
                id: 'cascade-heatmap',
                type: 'fill',
                source: 'cascade-zones',
                paint: {
                    'fill-color': [
                        'interpolate',
                        ['linear'],
                        ['get', 'risk_score'],
                        0, 'rgba(0, 0, 0, 0)',
                        0.5, 'rgba(234, 179, 8, 0.4)',
                        1.0, 'rgba(239, 68, 68, 0.6)'
                    ],
                    'fill-outline-color': '#ef4444'
                }
            });

            // 2. Reroute Lines Layer (Animated WebSocket)
            map.current.addSource('reroutes', {
                type: 'geojson',
                data: { type: 'FeatureCollection', features: [] }
            });
            
            map.current.addLayer({
                id: 'reroutes-line',
                type: 'line',
                source: 'reroutes',
                paint: {
                    'line-color': '#6366f1',
                    'line-width': 4,
                    'line-dasharray': [0, 2, 2]
                }
            });

            // 3. Incidents Layer (Colored Circle Markers)
            map.current.addSource('incidents', {
                type: 'geojson',
                data: { type: 'FeatureCollection', features: [] }
            });
            
            map.current.addLayer({
                id: 'incidents-layer',
                type: 'circle',
                source: 'incidents',
                paint: {
                    'circle-radius': 8,
                    'circle-color': [
                        'interpolate',
                        ['linear'],
                        ['get', 'severity'],
                        0.0, '#10b981', // green (low)
                        0.4, '#facc15', // yellow (medium)
                        0.7, '#f97316', // orange (high)
                        1.0, '#ef4444'  // red (critical)
                    ],
                    'circle-stroke-width': 2,
                    'circle-stroke-color': '#1e293b'
                }
            });
            
            animateLine();
        });

        // Setup WebSocket for Live Rerouting
        const ws = new WebSocket('ws://localhost:8000/api/v1/reroute/live');
        ws.onmessage = (event) => {
            if (!map.current || !map.current.isStyleLoaded()) return;
            try {
                const data = JSON.parse(event.data);
                const source = map.current.getSource('reroutes') as maplibregl.GeoJSONSource;
                if (source && data.type === 'FeatureCollection') {
                    source.setData(data);
                }
            } catch (e) {
                console.error("Live reroute parse error", e);
            }
        };

        return () => {
            ws.close();
            map.current?.remove();
        };
    }, []);

    // Dashed line animation loop
    let step = 0;
    const animateLine = () => {
        if (map.current && map.current.isStyleLoaded() && map.current.getLayer('reroutes-line')) {
            step = (step + 1) % 10;
            map.current.setPaintProperty('reroutes-line', 'line-dasharray', [step, 2, 2]);
        }
        requestAnimationFrame(animateLine);
    };

    // Data Fetching Loop
    useEffect(() => {
        const fetchData = async () => {
            try {
                const incRes = await fetch('/api/v1/incidents?size=200');
                if (incRes.ok) {
                    const incData = await incRes.json();
                    setIncidents(incData.items);
                    
                    if (map.current && map.current.isStyleLoaded()) {
                        const geojson: GeoJSON.FeatureCollection = {
                            type: 'FeatureCollection',
                            features: incData.items.filter((i: IncidentRead) => i.lat && i.lon).map((inc: IncidentRead) => ({
                                type: 'Feature',
                                geometry: { type: 'Point', coordinates: [inc.lon!, inc.lat!] },
                                properties: { severity: inc.severity, type: inc.type }
                            }))
                        };
                        const source = map.current.getSource('incidents') as maplibregl.GeoJSONSource;
                        if (source) source.setData(geojson);
                    }
                }

                const casRes = await fetch('/api/v1/predict/cascade', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ trigger: { type: "weather", intensity: 0.8 } })
                });
                
                if (casRes.ok) {
                    const casData = await casRes.json().catch(() => null);
                    if (casData && casData.type === 'FeatureCollection') {
                        if (map.current && map.current.isStyleLoaded()) {
                            const source = map.current.getSource('cascade-zones') as maplibregl.GeoJSONSource;
                            if (source) source.setData(casData);
                        }
                    }
                }
            } catch (err) {
                console.error("Failed to fetch map data", err);
            }
        };

        fetchData();
        const interval = setInterval(fetchData, 30000);
        return () => clearInterval(interval);
    }, []);

    return (
        <div style={{ width: '100vw', height: '100vh', position: 'relative' }}>
            <div ref={mapContainer} style={{ width: '100%', height: '100%' }} />
            
            <div style={styles.overlay}>
                <h2 style={styles.title}>Live Urban Twin</h2>
                
                <div style={styles.statGrid}>
                    <div style={styles.statBox}>
                        <div style={styles.statLabel}>Active Incidents</div>
                        <div style={styles.statValue}>{incidents.length}</div>
                    </div>
                    
                    <div style={styles.statBox}>
                        <div style={styles.statLabel}>Avg Severity</div>
                        <div style={{...styles.statValue, color: '#facc15'}}>
                            {incidents.length 
                                ? (incidents.reduce((acc, i) => acc + i.severity, 0) / incidents.length).toFixed(2) 
                                : '0.00'}
                        </div>
                    </div>
                </div>

                <div style={styles.legend}>
                    <div style={styles.legendItem}>
                        <span style={{...styles.dot, background: '#10b981'}}></span> Low Severity
                    </div>
                    <div style={styles.legendItem}>
                        <span style={{...styles.dot, background: '#facc15'}}></span> Medium Severity
                    </div>
                    <div style={styles.legendItem}>
                        <span style={{...styles.dot, background: '#f97316'}}></span> High Severity
                    </div>
                    <div style={styles.legendItem}>
                        <span style={{...styles.dot, background: '#ef4444'}}></span> Critical
                    </div>
                </div>
            </div>
        </div>
    );
}

const styles: Record<string, React.CSSProperties> = {
    overlay: {
        position: 'absolute',
        top: '20px',
        left: '20px',
        background: 'rgba(15, 23, 42, 0.75)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.1)',
        padding: '1.5rem',
        borderRadius: '20px',
        color: 'white',
        fontFamily: "'Inter', sans-serif",
        boxShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.5)',
        zIndex: 10,
        minWidth: '280px'
    },
    title: {
        margin: '0 0 1.5rem 0',
        fontSize: '1.5rem',
        fontWeight: 700,
        background: 'linear-gradient(90deg, #38bdf8 0%, #818cf8 100%)',
        WebkitBackgroundClip: 'text',
        WebkitTextFillColor: 'transparent'
    },
    statGrid: {
        display: 'grid',
        gridTemplateColumns: '1fr 1fr',
        gap: '1rem',
        marginBottom: '1.5rem'
    },
    statBox: {
        background: 'rgba(255, 255, 255, 0.05)',
        padding: '1rem',
        borderRadius: '12px',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.25rem'
    },
    statLabel: {
        fontSize: '0.75rem',
        color: '#94a3b8',
        textTransform: 'uppercase',
        letterSpacing: '0.05em',
        fontWeight: 600
    },
    statValue: {
        fontSize: '2rem',
        fontWeight: 800,
        color: '#f8fafc'
    },
    legend: {
        display: 'flex',
        flexDirection: 'column',
        gap: '0.5rem',
        borderTop: '1px solid rgba(255, 255, 255, 0.1)',
        paddingTop: '1.5rem'
    },
    legendItem: {
        display: 'flex',
        alignItems: 'center',
        gap: '0.75rem',
        fontSize: '0.875rem',
        color: '#cbd5e1',
        fontWeight: 500
    },
    dot: {
        width: '12px',
        height: '12px',
        borderRadius: '50%',
        boxShadow: '0 0 10px rgba(255,255,255,0.2)'
    }
};
