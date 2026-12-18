(() => {
    'use strict';

    // Guidance targets are intentionally advisory. The AI service's pose_ok remains
    // the sole authority for enrollment acceptance and capture timing.
    const TARGETS = {
        frontal: { yaw: [-12, 12], pitch: [-12, 12] },
        left: { yaw: [20, 30], pitch: [-18, 18] },
        right: { yaw: [-30, -20], pitch: [-18, 18] },
        up: { yaw: [-15, 15], pitch: [15, 20] },
        down: { yaw: [-15, 15], pitch: [-20, -15] },
    };

    const NEXT_POSE_PROMPTS = {
        frontal: 'Nhìn thẳng vào camera.',
        left: 'Quay sang trái một chút.',
        right: 'Quay sang phải một chút.',
        up: 'Ngẩng đầu lên một chút.',
        down: 'Cúi đầu xuống một chút.',
    };

    const finite = (value) => value !== null && value !== undefined && Number.isFinite(Number(value));
    const degrees = (amount) => `${Math.max(1, Math.round(Math.abs(amount)))}°`;
    const inRange = (value, range) => value >= range[0] && value <= range[1];

    function horizontalInstruction(delta) {
        if (delta > 0) return `Xoay trái thêm ${degrees(delta)}.`;
        return `Xoay phải thêm ${degrees(delta)}.`;
    }

    function verticalInstruction(delta) {
        if (delta > 0) return `Ngẩng đầu thêm ${degrees(delta)}.`;
        return `Cúi đầu thêm ${degrees(delta)}.`;
    }

    function correctAxis(value, range, instruction, allowOverturn = true, overturnInstruction = null) {
        if (inRange(value, range)) return null;
        if (value < range[0]) return instruction(range[0] - value);
        const delta = value - range[1];
        if (allowOverturn) return overturnInstruction ? overturnInstruction(degrees(delta)) : `Xoay quá mức, vui lòng quay lại khoảng ${degrees(delta)}.`;
        return instruction(range[1] - value);
    }

    function instruction(payload, expectedPose) {
        // This update advances expected_pose but can still contain measurements
        // from the frame just captured for the previous pose.
        if (String(payload?.observation_status || '').toUpperCase() === 'CAPTURED'
                || String(payload?.feedback_code || '').toUpperCase() === 'CAPTURED') {
            return NEXT_POSE_PROMPTS[expectedPose] || '';
        }
        if (payload?.quality_ok === false) {
            // Show our Vietnamese quality messages, never raw detector text.
            return window.AI1EnrollmentUI?.guidanceFor({
                ...payload, reason: '', expected_pose: '', detected_pose: '',
            }) || 'Ảnh chưa đạt yêu cầu. Giữ yên và nhìn rõ vào camera.';
        }
        if (payload?.pose_ok === true) return 'Đúng góc, giữ yên.';
        if (!payload || !finite(payload.yaw) || !finite(payload.pitch) || !TARGETS[expectedPose]) {
            const qualityPassed = /pose tracking quality checks passed/i.test(
                String(payload?.instruction || payload?.reason || '')
            );
            if (qualityPassed) return NEXT_POSE_PROMPTS[expectedPose] || 'Giữ yên để camera lấy mẫu.';
            return NEXT_POSE_PROMPTS[expectedPose] || 'Đang kiểm tra hướng khuôn mặt.';
        }

        const yaw = Number(payload.yaw);
        const pitch = Number(payload.pitch);
        const target = TARGETS[expectedPose];

        if (expectedPose === 'frontal') {
            const yawCorrection = correctAxis(yaw, target.yaw, horizontalInstruction, false);
            if (yawCorrection) return yawCorrection;
            const pitchCorrection = correctAxis(pitch, target.pitch, verticalInstruction, false);
            return pitchCorrection || 'Nhìn thẳng và giữ đầu cân bằng.';
        }

        if (expectedPose === 'left' || expectedPose === 'right') {
            // Existing AI accepts these poses only while pitch is within ±18°.
            const pitchCorrection = correctAxis(pitch, target.pitch, verticalInstruction, false);
            if (pitchCorrection) return pitchCorrection;

            if (expectedPose === 'left') {
                if (yaw < target.yaw[0]) return horizontalInstruction(target.yaw[0] - yaw);
                if (yaw > target.yaw[1]) return `Xoay quá mức, vui lòng quay lại khoảng ${degrees(yaw - target.yaw[1])}.`;
            } else {
                if (yaw > target.yaw[1]) return horizontalInstruction(target.yaw[1] - yaw);
                if (yaw < target.yaw[0]) return `Xoay quá mức, vui lòng quay lại khoảng ${degrees(target.yaw[0] - yaw)}.`;
            }
            return 'Giữ hướng này.';
        }

        // For up/down, the current AI requires |yaw| <= 15° before testing pitch.
        const yawCorrection = correctAxis(yaw, target.yaw, horizontalInstruction, false);
        if (yawCorrection) return yawCorrection;
        if (expectedPose === 'up') {
            if (pitch < target.pitch[0]) return verticalInstruction(target.pitch[0] - pitch);
            if (pitch > target.pitch[1]) return `Ngẩng quá mức, vui lòng hạ cằm khoảng ${degrees(pitch - target.pitch[1])}.`;
        } else {
            if (pitch > target.pitch[1]) return verticalInstruction(target.pitch[1] - pitch);
            if (pitch < target.pitch[0]) return `Cúi quá mức, vui lòng nâng cằm khoảng ${degrees(target.pitch[0] - pitch)}.`;
        }
        return 'Giữ hướng này.';
    }

    function kioskInstruction(payload, expectedPose, requestMs = 0) {
        const target = NEXT_POSE_PROMPTS[expectedPose] || 'Nhìn vào camera.';
        const age = payload?.observation_age_ms;
        const code = String(payload?.feedback_code || '').trim().toUpperCase();
        const status = String(payload?.observation_status || '').trim().toUpperCase();
        if (code === 'NO_FRAME' || code === 'STALE_FRAME') {
            return 'Đang chờ ảnh mới từ camera.';
        }
        const fresh = finite(age) && Number(age) >= 0
            && Number(age) + Math.max(0, Number(requestMs) || 0) <= 800;
        if (!fresh || code === 'CAPTURED' || status === 'CAPTURED') {
            return target + ' Giữ yên đến khi chuyển góc.';
        }

        const qualityCode = String(payload?.quality_code || '').trim().toUpperCase();
        if (qualityCode && !['PASS', 'OK'].includes(qualityCode)) {
            return window.AI1EnrollmentUI?.guidanceFor({
                ...payload, reason: '', expected_pose: '', detected_pose: '',
            }) || target;
        }
        if (payload?.pose_ok === true || Number(payload?.stable_frame_count) > 0) {
            return 'Đúng góc. Giữ yên đến khi sang góc tiếp theo.';
        }
        // Avoid counter-steering from a frame taken before the user moved.
        return target + ' Giữ yên đến khi chuyển góc.';
    }

    window.AI1PoseGuidance = { instruction, kioskInstruction };
})();
