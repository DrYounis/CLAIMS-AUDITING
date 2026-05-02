// --- STEALTH LATENCY GENERATOR ---
const now = new Date();
const hour = now.getHours();

// 1. Base delay (e.g., 5 minutes in milliseconds)
let delay = 300000;

// 2. Add "Burstiness" (The Long-Tail)
const randomFactor = Math.random();
if (randomFactor > 0.92) {
    // 8% chance of a "Distraction Spike" (15-30 minutes)
    delay = 900000 + (Math.random() * 900000);
} else {
    // Standard human variance (Adds/Subtracts 1-3 minutes)
    delay += (Math.random() - 0.5) * 180000;
}

// 3. The "Afternoon Slump" (Slow down between 2pm-4pm)
if (hour >= 14 && hour <= 16) {
    delay *= 1.4;
}

return {
    delay_ms: Math.floor(delay),
    timestamp: now.toISOString()
};
