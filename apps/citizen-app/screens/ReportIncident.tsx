import React, { useState, useEffect, useRef } from 'react';
import type { components } from '../types/api';

type IncidentCreate = components['schemas']['IncidentCreate'];

export default function ReportIncident() {
    const [type, setType] = useState<string>('pothole');
    const [description, setDescription] = useState<string>('');
    const [photo, setPhoto] = useState<File | null>(null);
    const [photoPreview, setPhotoPreview] = useState<string | null>(null);
    const [location, setLocation] = useState<{lat: number, lon: number} | null>(null);
    const [loading, setLoading] = useState<boolean>(false);
    const [severityResult, setSeverityResult] = useState<number | string | null>(null);
    const [errorMsg, setErrorMsg] = useState<string | null>(null);

    const fileInputRef = useRef<HTMLInputElement>(null);

    // Auto-detect GPS coordinates on mount
    useEffect(() => {
        if ('geolocation' in navigator) {
            navigator.geolocation.getCurrentPosition(
                (pos) => setLocation({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
                (err) => setErrorMsg('Location access denied or unavailable.')
            );
        } else {
            setErrorMsg('Geolocation is not supported by your browser.');
        }

        // Try to flush offline queue
        flushOfflineQueue();
    }, []);

    const flushOfflineQueue = async () => {
        const queueStr = localStorage.getItem('offline_incident_queue');
        if (!queueStr) return;
        
        try {
            const queue: IncidentCreate[] = JSON.parse(queueStr);
            const remainingQueue: IncidentCreate[] = [];
            
            for (const item of queue) {
                try {
                    await postIncident(item);
                } catch (e) {
                    remainingQueue.push(item);
                }
            }
            
            if (remainingQueue.length === 0) {
                localStorage.removeItem('offline_incident_queue');
            } else {
                localStorage.setItem('offline_incident_queue', JSON.stringify(remainingQueue));
            }
        } catch (error) {
            console.error('Error flushing offline queue', error);
        }
    };

    const postIncident = async (payload: IncidentCreate) => {
        const response = await fetch('/api/v1/incidents', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        if (!response.ok) throw new Error('API error');
        return await response.json();
    };

    const handlePhotoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        if (e.target.files && e.target.files[0]) {
            const file = e.target.files[0];
            setPhoto(file);
            setPhotoPreview(URL.createObjectURL(file));
        }
    };

    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        setErrorMsg(null);
        setSeverityResult(null);

        if (!location) {
            setErrorMsg('GPS coordinates are required to report an incident.');
            return;
        }

        const payload: IncidentCreate = {
            type,
            severity: 0.0,
            description,
            lat: location.lat,
            lon: location.lon,
            photo_url: photoPreview || undefined 
        };

        setLoading(true);
        try {
            const data = await postIncident(payload);
            setSeverityResult(data.severity || 'Unknown');
        } catch (error) {
            // Offline queueing
            const queueStr = localStorage.getItem('offline_incident_queue');
            const queue: IncidentCreate[] = queueStr ? JSON.parse(queueStr) : [];
            queue.push(payload);
            localStorage.setItem('offline_incident_queue', JSON.stringify(queue));
            setErrorMsg('You appear to be offline. Your incident has been queued and will be uploaded when connection is restored.');
        } finally {
            setLoading(false);
        }
    };

    return (
        <div style={styles.container}>
            <div style={styles.card}>
                <h1 style={styles.title}>Report an Incident</h1>
                <p style={styles.subtitle}>Help us keep the city moving by reporting infrastructure issues instantly.</p>

                {severityResult && (
                    <div style={styles.successBanner}>
                        <strong>Success!</strong> Incident reported. Assigned Severity: <span style={styles.severityBadge}>{severityResult}</span>
                    </div>
                )}
                {errorMsg && (
                    <div style={styles.errorBanner}>
                        {errorMsg}
                    </div>
                )}

                <form onSubmit={handleSubmit} style={styles.form}>
                    <div style={styles.formGroup}>
                        <label style={styles.label}>Incident Type</label>
                        <select 
                            value={type} 
                            onChange={e => setType(e.target.value)}
                            style={styles.input}
                        >
                            <option value="pothole">Pothole</option>
                            <option value="waterlogging">Waterlogging</option>
                            <option value="accident">Accident</option>
                            <option value="road-blockage">Road Blockage</option>
                        </select>
                    </div>

                    <div style={styles.formGroup}>
                        <label style={styles.label}>Location</label>
                        <div style={styles.locationBox}>
                            {location 
                                ? `Lat: ${location.lat.toFixed(4)}, Lon: ${location.lon.toFixed(4)}` 
                                : 'Locating...'}
                        </div>
                    </div>

                    <div style={styles.formGroup}>
                        <label style={styles.label}>Photo (Optional)</label>
                        <input 
                            type="file" 
                            accept="image/*" 
                            capture="environment" // Suggests mobile camera
                            ref={fileInputRef}
                            onChange={handlePhotoChange}
                            style={{ display: 'none' }}
                        />
                        <button 
                            type="button" 
                            onClick={() => fileInputRef.current?.click()}
                            style={styles.uploadBtn}
                        >
                            {photo ? 'Change Photo' : 'Take or Upload Photo'}
                        </button>
                        {photoPreview && (
                            <img src={photoPreview} alt="Preview" style={styles.previewImage} />
                        )}
                    </div>

                    <div style={styles.formGroup}>
                        <label style={styles.label}>Description (Optional)</label>
                        <textarea 
                            value={description}
                            onChange={e => setDescription(e.target.value)}
                            placeholder="Add more details..."
                            style={{...styles.input, height: '100px', resize: 'vertical'}}
                        />
                    </div>

                    <button 
                        type="submit" 
                        disabled={loading || !location}
                        style={{...styles.submitBtn, opacity: (loading || !location) ? 0.6 : 1}}
                    >
                        {loading ? 'Submitting...' : 'Submit Report'}
                    </button>
                </form>
            </div>
        </div>
    );
}

const styles: Record<string, React.CSSProperties> = {
    container: {
        minHeight: '100vh',
        background: 'linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '2rem',
        fontFamily: "'Inter', sans-serif"
    },
    card: {
        background: 'rgba(255, 255, 255, 0.05)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.1)',
        borderRadius: '24px',
        padding: '2.5rem',
        width: '100%',
        maxWidth: '500px',
        boxShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.5)'
    },
    title: {
        color: '#ffffff',
        fontSize: '2rem',
        fontWeight: 700,
        marginBottom: '0.5rem',
        textAlign: 'center'
    },
    subtitle: {
        color: '#94a3b8',
        fontSize: '1rem',
        textAlign: 'center',
        marginBottom: '2rem'
    },
    form: {
        display: 'flex',
        flexDirection: 'column',
        gap: '1.5rem'
    },
    formGroup: {
        display: 'flex',
        flexDirection: 'column',
        gap: '0.5rem'
    },
    label: {
        color: '#e2e8f0',
        fontSize: '0.875rem',
        fontWeight: 500
    },
    input: {
        background: 'rgba(0, 0, 0, 0.2)',
        border: '1px solid rgba(255, 255, 255, 0.1)',
        borderRadius: '12px',
        padding: '0.75rem 1rem',
        color: '#ffffff',
        fontSize: '1rem',
        outline: 'none',
        transition: 'border-color 0.2s ease',
    },
    locationBox: {
        background: 'rgba(16, 185, 129, 0.1)',
        border: '1px solid rgba(16, 185, 129, 0.2)',
        color: '#34d399',
        padding: '0.75rem 1rem',
        borderRadius: '12px',
        fontSize: '0.875rem',
        display: 'flex',
        alignItems: 'center',
        fontWeight: 500
    },
    uploadBtn: {
        background: 'rgba(255, 255, 255, 0.1)',
        border: '1px dashed rgba(255, 255, 255, 0.3)',
        borderRadius: '12px',
        padding: '1rem',
        color: '#e2e8f0',
        cursor: 'pointer',
        fontSize: '0.875rem',
        fontWeight: 500,
        transition: 'all 0.2s ease'
    },
    previewImage: {
        marginTop: '1rem',
        width: '100%',
        height: '200px',
        objectFit: 'cover',
        borderRadius: '12px',
        border: '1px solid rgba(255, 255, 255, 0.1)'
    },
    submitBtn: {
        background: 'linear-gradient(90deg, #6366f1 0%, #8b5cf6 100%)',
        color: '#ffffff',
        border: 'none',
        padding: '1rem',
        borderRadius: '12px',
        fontSize: '1.125rem',
        fontWeight: 600,
        cursor: 'pointer',
        marginTop: '1rem',
        boxShadow: '0 10px 15px -3px rgba(99, 102, 241, 0.4)',
        transition: 'transform 0.2s ease, opacity 0.2s ease'
    },
    successBanner: {
        background: 'rgba(16, 185, 129, 0.1)',
        border: '1px solid rgba(16, 185, 129, 0.2)',
        color: '#34d399',
        padding: '1rem',
        borderRadius: '12px',
        marginBottom: '1.5rem',
        fontSize: '0.875rem'
    },
    errorBanner: {
        background: 'rgba(239, 68, 68, 0.1)',
        border: '1px solid rgba(239, 68, 68, 0.2)',
        color: '#f87171',
        padding: '1rem',
        borderRadius: '12px',
        marginBottom: '1.5rem',
        fontSize: '0.875rem'
    },
    severityBadge: {
        background: '#ef4444',
        color: '#ffffff',
        padding: '0.25rem 0.5rem',
        borderRadius: '4px',
        marginLeft: '0.5rem',
        fontWeight: 'bold',
        textTransform: 'uppercase'
    }
};
