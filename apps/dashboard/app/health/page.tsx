"use client";

import React, { useEffect, useState } from 'react';

interface HealthCheck {
  status: string;
  uptime_seconds: number;
  version: string;
  environment: string;
  checks: Record<string, string>;
}

const SERVICE_META: Record<string, { label: string; icon: string }> = {
  postgres: { label: 'PostgreSQL', icon: '🐘' },
  redis:    { label: 'Redis',      icon: '🔴' },
  kafka:    { label: 'Kafka',      icon: '📨' },
  neo4j:    { label: 'Neo4j',      icon: '🔗' },
};

export default function HealthPage() {
  const [health, setHealth] = useState<HealthCheck | null>(null);
  const [apiUp, setApiUp] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchHealth = async () => {
    try {
      const res = await fetch('/health');
      if (res.ok) {
        const data = await res.json();
        setHealth(data);
        setApiUp(true);
      } else {
        setApiUp(false);
      }
    } catch {
      setApiUp(false);
      setHealth(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHealth();
    const interval = setInterval(fetchHealth, 10000);
    return () => clearInterval(interval);
  }, []);

  const formatUptime = (s: number) => {
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = Math.floor(s % 60);
    return `${h}h ${m}m ${sec}s`;
  };

  return (
    <div style={styles.page}>
      <h1 style={styles.title}>System Health</h1>
      <p style={styles.subtitle}>Live connectivity status of all TensorCrew backing services. Auto-refreshes every 10 seconds.</p>

      {/* API Card */}
      <div style={styles.grid}>
        <div style={{ ...styles.card, borderColor: apiUp ? '#10b981' : apiUp === false ? '#ef4444' : '#475569' }}>
          <div style={styles.cardHeader}>
            <span style={{ fontSize: '1.75rem' }}>🚀</span>
            <span style={styles.cardLabel}>FastAPI</span>
            <span style={{ ...styles.badge, background: apiUp ? '#10b981' : '#ef4444' }}>
              {loading ? '...' : apiUp ? 'UP' : 'DOWN'}
            </span>
          </div>
          {health && (
            <div style={styles.meta}>
              <div>Version: <strong>{health.version}</strong></div>
              <div>Env: <strong>{health.environment}</strong></div>
              <div>Uptime: <strong>{formatUptime(health.uptime_seconds)}</strong></div>
            </div>
          )}
        </div>

        {/* Backing Service Cards */}
        {Object.entries(SERVICE_META).map(([key, { label, icon }]) => {
          const status = health?.checks?.[key];
          const isOk = status === 'ok';
          const isDown = status && status !== 'ok';

          return (
            <div key={key} style={{ ...styles.card, borderColor: isOk ? '#10b981' : isDown ? '#ef4444' : '#475569' }}>
              <div style={styles.cardHeader}>
                <span style={{ fontSize: '1.75rem' }}>{icon}</span>
                <span style={styles.cardLabel}>{label}</span>
                <span style={{ ...styles.badge, background: isOk ? '#10b981' : isDown ? '#ef4444' : '#475569' }}>
                  {loading ? '...' : isOk ? 'UP' : isDown ? 'DOWN' : 'N/A'}
                </span>
              </div>
              {isDown && (
                <div style={{ color: '#f87171', fontSize: '0.75rem', marginTop: '0.75rem', wordBreak: 'break-all' }}>
                  {status}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Overall Status Banner */}
      {health && (
        <div style={{
          ...styles.banner,
          background: health.status === 'ok' ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.1)',
          borderColor: health.status === 'ok' ? '#10b981' : '#ef4444',
          color: health.status === 'ok' ? '#34d399' : '#f87171',
        }}>
          Overall: <strong>{health.status.toUpperCase()}</strong>
        </div>
      )}
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  page: {
    minHeight: '100vh',
    background: 'linear-gradient(160deg, #020617 0%, #0f172a 40%, #1e1b4b 100%)',
    padding: '3rem',
    fontFamily: "'Inter', sans-serif",
  },
  title: {
    fontSize: '2.25rem',
    fontWeight: 800,
    background: 'linear-gradient(90deg, #10b981, #38bdf8)',
    WebkitBackgroundClip: 'text',
    WebkitTextFillColor: 'transparent',
    marginBottom: '0.5rem',
  },
  subtitle: {
    color: '#64748b',
    fontSize: '1rem',
    marginBottom: '2.5rem',
  },
  grid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
    gap: '1.5rem',
    marginBottom: '2rem',
  },
  card: {
    background: 'rgba(30,41,59,0.7)',
    backdropFilter: 'blur(12px)',
    border: '1.5px solid',
    borderRadius: '20px',
    padding: '1.75rem',
    transition: 'border-color 0.3s ease',
  },
  cardHeader: {
    display: 'flex',
    alignItems: 'center',
    gap: '0.75rem',
  },
  cardLabel: {
    fontSize: '1.125rem',
    fontWeight: 700,
    color: '#f8fafc',
    flex: 1,
  },
  badge: {
    padding: '4px 12px',
    borderRadius: '8px',
    fontSize: '0.7rem',
    fontWeight: 800,
    color: '#fff',
    letterSpacing: '0.08em',
  },
  meta: {
    marginTop: '1rem',
    display: 'flex',
    flexDirection: 'column',
    gap: '0.25rem',
    fontSize: '0.8rem',
    color: '#94a3b8',
  },
  banner: {
    padding: '1.25rem',
    borderRadius: '16px',
    border: '1px solid',
    textAlign: 'center',
    fontSize: '1.125rem',
    fontWeight: 600,
  },
};
