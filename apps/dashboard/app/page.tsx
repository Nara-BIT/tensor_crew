"use client";
import Link from 'next/link';

export default function HomePage() {
  const links = [
    { href: '/map',       label: 'Live Map',           icon: '🗺️',  desc: '3D city map with incident markers & heatmaps' },
    { href: '/incidents', label: 'Incident Log',       icon: '📋',  desc: 'Sortable, filterable table of all reports' },
    { href: '/simulate',  label: 'Cascade Simulator',  icon: '⚡',  desc: 'Trigger synthetic events & watch failures propagate' },
    { href: '/health',    label: 'System Health',       icon: '💚',  desc: 'Live status of all backing services' },
  ];

  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: '3rem', background: 'linear-gradient(160deg, #020617 0%, #0f172a 40%, #1e1b4b 100%)' }}>
      <h1 style={{ fontSize: '3rem', fontWeight: 800, background: 'linear-gradient(90deg, #38bdf8, #818cf8, #a78bfa)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', marginBottom: '0.5rem' }}>
        TensorCrew
      </h1>
      <p style={{ color: '#64748b', fontSize: '1.125rem', marginBottom: '3rem', maxWidth: '500px', textAlign: 'center' }}>
        Self-Healing Urban Digital Twin — Authority Dashboard
      </p>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '1.5rem', maxWidth: '900px', width: '100%' }}>
        {links.map(l => (
          <Link key={l.href} href={l.href} style={{ background: 'rgba(30,41,59,0.7)', backdropFilter: 'blur(12px)', border: '1px solid rgba(255,255,255,0.06)', borderRadius: '20px', padding: '2rem', display: 'flex', flexDirection: 'column', gap: '0.75rem', transition: 'transform 0.2s, border-color 0.2s', cursor: 'pointer' }}>
            <span style={{ fontSize: '2rem' }}>{l.icon}</span>
            <span style={{ fontSize: '1.25rem', fontWeight: 700, color: '#f8fafc' }}>{l.label}</span>
            <span style={{ fontSize: '0.875rem', color: '#94a3b8', lineHeight: 1.4 }}>{l.desc}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}
