(function(root, factory){
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.LCVad = api;
})(typeof window !== 'undefined' ? window : globalThis, function(){
  'use strict';

  const DEFAULTS = Object.freeze({
    minDurationMs: 800,
    silenceMs: 1500,
    maxDurationMs: 15000,
    noSpeechMs: 5000,
    calibrateMs: 200,
    minSpeechRms: 0.022,
    maxSpeechRms: 0.25,
    noiseMultiplier: 2.2,
    noiseMargin: 0.014,
    onsetFrames: 2,
    noiseAlphaUp: 0.06,
    noiseAlphaDown: 0.15,
    idleHumAlphaUp: 0.08,
  });

  function clamp(val, min, max){
    return Math.max(min, Math.min(max, val));
  }

  function computeRms(samples){
    if (!samples || !samples.length) return 0;
    let sumSq = 0;
    for (let i = 0; i < samples.length; i += 1){
      const norm = (samples[i] - 128) / 128;
      sumSq += norm * norm;
    }
    return clamp(Math.sqrt(sumSq / samples.length), 0, 1);
  }

  function computeThreshold(noiseFloor, cfg){
    const raw = Math.max(cfg.minSpeechRms, noiseFloor * cfg.noiseMultiplier + cfg.noiseMargin);
    return clamp(raw, cfg.minSpeechRms, cfg.maxSpeechRms);
  }

  function createVadTracker(options){
    const cfg = Object.assign({}, DEFAULTS, options || {});
    const startedAt = typeof cfg.startedAt === 'number' ? cfg.startedAt : 0;

    let noiseFloor = typeof cfg.initialNoiseFloor === 'number' ? clamp(cfg.initialNoiseFloor, 0, cfg.maxSpeechRms) : 0;
    let calSum = 0;
    let calCount = 0;
    let calibrated = false;
    let speechDetected = false;
    let onsetCount = 0;
    let lastSpeechAt = startedAt;
    let lastRms = 0;
    let lastElapsedMs = 0;
    let threshold = computeThreshold(noiseFloor, cfg);
    let stopped = false;
    let reason = null;
    let speakingNow = false;

    function update(input, nowMs){
      if (stopped) return null;
      const elapsedMs = Math.max(0, nowMs - startedAt);
      lastElapsedMs = elapsedMs;

      const rms = (input && typeof input === 'object' && typeof input.rms === 'number')
        ? clamp(input.rms, 0, 1)
        : computeRms(input);
      lastRms = rms;

      if (elapsedMs >= cfg.maxDurationMs){
        stopped = true;
        reason = 'max_duration';
        speakingNow = false;
        return reason;
      }

      if (elapsedMs < cfg.calibrateMs){
        calSum += rms;
        calCount += 1;
        // Track the quieter floor so immediate speech on tap isn't absorbed as noise.
        noiseFloor = calCount === 1
          ? clamp(rms, 0, cfg.maxSpeechRms)
          : clamp(Math.min(noiseFloor, rms), 0, cfg.maxSpeechRms);
        threshold = computeThreshold(noiseFloor, cfg);
        speakingNow = false;
        return null;
      }

      if (!calibrated){
        calibrated = true;
        if (calCount > 0){
          noiseFloor = clamp(Math.min(noiseFloor, calSum / calCount), 0, cfg.maxSpeechRms);
        }
        threshold = computeThreshold(noiseFloor, cfg);
      }

      const isActive = rms >= threshold;
      if (isActive){
        onsetCount += 1;
        speakingNow = onsetCount >= cfg.onsetFrames || speechDetected;
        if (!speechDetected && onsetCount >= cfg.onsetFrames){
          speechDetected = true;
          lastSpeechAt = nowMs;
        } else if (speechDetected){
          lastSpeechAt = nowMs;
        }
      } else {
        onsetCount = 0;
        speakingNow = false;
        const alpha = rms > noiseFloor
          ? (speechDetected ? cfg.noiseAlphaUp : cfg.idleHumAlphaUp)
          : cfg.noiseAlphaDown;
        noiseFloor = clamp(noiseFloor + (rms - noiseFloor) * alpha, 0, cfg.maxSpeechRms);
        threshold = computeThreshold(noiseFloor, cfg);
      }

      if (!speechDetected){
        if (elapsedMs >= cfg.noSpeechMs){
          stopped = true;
          reason = 'no_speech';
          return reason;
        }
        return null;
      }

      const silenceMs = Math.max(0, nowMs - lastSpeechAt);
      if (elapsedMs >= cfg.minDurationMs && silenceMs >= cfg.silenceMs){
        stopped = true;
        reason = 'auto_stop';
        return reason;
      }
      return null;
    }

    function stop(manualReason){
      if (stopped) return reason;
      stopped = true;
      reason = manualReason || 'manual';
      speakingNow = false;
      return reason;
    }

    function status(){
      return {
        startedAt,
        elapsedMs: lastElapsedMs,
        speechDetected,
        speakingNow,
        silenceMs: speechDetected ? Math.max(0, (startedAt + lastElapsedMs) - lastSpeechAt) : 0,
        noiseFloor,
        threshold,
        lastRms,
        calibrated,
        stopped,
        reason,
      };
    }

    return { update, stop, status, config: cfg };
  }

  return { DEFAULTS, computeRms, computeThreshold, createVadTracker };
});
