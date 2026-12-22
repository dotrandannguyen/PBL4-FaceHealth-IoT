(() => {
    const root = document.querySelector('[data-attendance-terminal]');
    if (!root) return;

    const csrfToken = root.dataset.csrf || '';
    const deviceId = root.dataset.deviceId || '';
    const deviceReady = root.dataset.deviceReady === 'true' && /^\d+$/.test(deviceId);
    const autoPilot = root.dataset.autoPilot === 'true';
    const touchToWake = root.dataset.touchToWake === 'true';
    const clock = root.querySelector('[data-terminal-clock]');
    const date = root.querySelector('[data-terminal-date]');
    const status = root.querySelector('[data-terminal-status]');
    const result = root.querySelector('[data-terminal-result]');
    const resultOverlay = root.querySelector('[data-terminal-result-overlay]');
    const resultCard = resultOverlay?.querySelector('.terminal-result-card');
    const resultTitle = root.querySelector('[data-terminal-result-title]');
    const resultGreeting = root.querySelector('[data-terminal-result-greeting]');
    const resultMessage = root.querySelector('[data-terminal-result-message]');
    const hint = root.querySelector('[data-terminal-hint]');
    const defaultHint = hint.textContent;
    const cameraWrap = root.querySelector('[data-terminal-camera-wrap]');
    const camera = root.querySelector('[data-terminal-camera]');
    const resultFrame = root.querySelector('[data-terminal-result-frame]');
    const cameraEmpty = root.querySelector('[data-terminal-camera-empty]');
    const scanRing = root.querySelector('[data-terminal-scan-ring]');
    const enrollmentPanel = root.querySelector('[data-terminal-enrollment]');
    const enrollmentProgress = root.querySelector('[data-terminal-enrollment-progress]');
    const enrollmentStep = root.querySelector('[data-terminal-enrollment-step]');
    const enrollmentMessage = root.querySelector('[data-terminal-enrollment-message]');
    const fullscreenButton = root.querySelector('[data-terminal-fullscreen]');
    const enrollmentUi = window.AI1EnrollmentUI;
    const enrollmentPoseLabels = {
        frontal: 'Nhìn thẳng', left: 'Xoay trái', right: 'Xoay phải',
        up: 'Ngẩng đầu', down: 'Cúi đầu',
    };
    const ENROLLMENT_STATUS_POLL_MS = 250;

    const userFacingMessage = (message, fallback) => {
        const text = typeof message === 'string' ? message.trim() : '';
        if (!text) return fallback;
        return /threshold|calibration|gallery|embedding|buffalo|arcface|fine.?tuned|onnx|512d|vector|database|mariadb|mysql|sql server|odbc|sha.?256|\bAI\b|\bmodel\b|\bAI1\b|127\.0\.0\.1:\d+|app\.py/i.test(text)
            ? fallback
            : text;
    };

    let scanLocked = false;
    let autoScanTimer = null;
    let cameraAvailable = false;
    let previewEnabled = false;
    let previewBusy = false;
    let previewTimer = null;
    let previewRequest = null;
    let previewObjectUrl = null;
    let enrollmentTimer = null;
    let enrollmentBusy = false;
    let enrollmentState = 'IDLE';
    let enrollmentScanLock = false;
    let lastEnrollmentNotice = '';
    let touchActive = false;
    let measuringHealth = false;
    let activeTriggerId = '';
    let matchedTriggerId = '';
    let handledTriggerId = '';
    let touchTimer = null;
    let touchBusy = false;
    const TOUCH_STATUS_POLL_MS = 350;

    const enterStandby = () => {
        stopPreview();
        cameraAvailable = false;
        window.clearTimeout(autoScanTimer);
        autoScanTimer = null;
        if (!scanLocked && !enrollmentScanLock) {
            measuringHealth = false;
            matchedTriggerId = '';
            camera.hidden = true;
            resultFrame.hidden = true;
            cameraEmpty.hidden = false;
            cameraEmpty.textContent = 'Đặt ngón tay lên cảm biến để bật camera chấm công.';
            setStatus('Chờ đặt tay lên cảm biến', 'idle');
            result.textContent = '';
            result.hidden = true;
            hint.textContent = 'Camera đang ở chế độ nghỉ. Đặt tay lên cảm biến để bắt đầu.';
            hint.hidden = false;
        }
    };

    const scheduleAutoScan = (delay) => {
        // In Touch-to-Wake mode (-EnableIoTDeviceApi), ESP8266 triggers recognition via :8082/api/iot/start.
        if (touchToWake || document.hidden || autoScanTimer !== null) return;
        autoScanTimer = window.setTimeout(() => {
            autoScanTimer = null;
            void runScan();
        }, delay);
    };

    const resultUi = resultOverlay && resultCard && resultTitle && resultGreeting && resultMessage
        && window.KioskResultOverlay
        ? window.KioskResultOverlay.mount({
            overlay: resultOverlay,
            card: resultCard,
            title: resultTitle,
            greeting: resultGreeting,
            message: resultMessage,
            onHidden: () => {
                scanLocked = false;
                if (enrollmentScanLock) return;
                if (touchToWake) {
                    if (activeTriggerId) handledTriggerId = activeTriggerId;
                    touchActive = false;
                    enterStandby();
                    return;
                }
                if (deviceReady && cameraAvailable) {
                    setStatus('Nhìn vào camera', 'idle');
                    hint.hidden = true;
                    scheduleAutoScan(900);
                } else if (deviceReady) {
                    setStatus('Camera chưa sẵn sàng', 'offline');
                    hint.hidden = true;
                }
            },
        })
        : null;

    const setStatus = (message, state) => {
        status.textContent = message;
        status.dataset.state = state;
        status.hidden = false;
    };

    const updateClock = () => {
        const now = new Date();
        clock.textContent = new Intl.DateTimeFormat('vi-VN', {
            timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', second: '2-digit',
            hourCycle: 'h23',
        }).format(now);
        date.textContent = new Intl.DateTimeFormat('vi-VN', {
            timeZone: 'Asia/Ho_Chi_Minh', weekday: 'long', day: '2-digit', month: 'long', year: 'numeric',
        }).format(now);
    };

    fullscreenButton?.addEventListener('click', async () => {
        try {
            if (!document.fullscreenElement) await document.documentElement.requestFullscreen();
            else await document.exitFullscreen();
        } catch {
            setStatus('Trình duyệt không cho phép bật toàn màn hình.', 'error');
        }
    });

    const updateEnrollmentRing = (payload, state) => {
        if (!scanRing) return;
        const active = payload.mode === 'AUTO'
            && (state === 'ENROLLING' || state === 'AWAITING_CONFIRMATION');
        const model = active && enrollmentUi
            ? enrollmentUi.buildRingModel(payload, { mirrorX: true })
            : { visible: false };
        if (!model.visible) {
            scanRing.replaceChildren();
            scanRing.hidden = true;
            return;
        }

        const namespace = 'http://www.w3.org/2000/svg';
        scanRing.setAttribute('viewBox', `0 0 ${model.width} ${model.height}`);
        scanRing.setAttribute('preserveAspectRatio', 'xMidYMid meet');
        scanRing.replaceChildren();
        model.segments.forEach((segment) => {
            const track = document.createElementNS(namespace, 'path');
            track.setAttribute('d', enrollmentUi.arcPath(
                model.centerX, model.centerY, model.radiusX, model.radiusY,
                segment.start, segment.trackExtent
            ));
            track.setAttribute('fill', 'none');
            track.setAttribute('stroke', '#d3dadd');
            track.setAttribute('stroke-width', String(model.strokeWidth));
            track.setAttribute('stroke-linecap', 'round');
            scanRing.appendChild(track);

            if (segment.extent <= 0) return;
            const progress = document.createElementNS(namespace, 'path');
            progress.setAttribute('d', enrollmentUi.arcPath(
                model.centerX, model.centerY, model.radiusX, model.radiusY,
                segment.start, segment.extent
            ));
            progress.setAttribute('fill', 'none');
            progress.setAttribute('stroke', segment.state === 'complete' ? '#176a3a'
                : (model.stableCount > 0 ? '#c38a22' : '#536d7a'));
            progress.setAttribute('stroke-width', String(model.strokeWidth + 1));
            progress.setAttribute('stroke-linecap', 'round');
            scanRing.appendChild(progress);
        });
        scanRing.hidden = false;
    };

    const refreshEnrollmentStatus = async () => {
        if (!deviceReady || document.hidden || enrollmentBusy) return;
        enrollmentBusy = true;
        const requestStarted = performance.now();
        try {
            const response = await fetch(`/?action=kiosk_enrollment_status&device_id=${encodeURIComponent(deviceId)}&ts=${Date.now()}`, {
                credentials: 'same-origin', cache: 'no-store',
            });
            const payload = await readJson(response);
            if (!response.ok || !payload.success) throw new Error(payload.message || 'Không đọc được phiên đăng ký.');
            const state = String(payload.state || 'IDLE');
            if (state === 'IDLE') {
                enrollmentPanel.hidden = true;
                updateEnrollmentRing({}, state);
                const wasLocked = enrollmentScanLock;
                enrollmentScanLock = false;
                if (enrollmentState !== 'IDLE' || wasLocked) {
                    enrollmentState = 'IDLE';
                    if (!scanLocked) {
                        if (touchToWake) {
                            if (touchActive) {
                                if (!previewEnabled) startPreview();
                            } else {
                                enterStandby();
                            }
                        } else {
                            setStatus('Nhìn vào camera', 'idle');
                            hint.hidden = true;
                            startPreview();
                            if (deviceReady && cameraAvailable) scheduleAutoScan(900);
                        }
                    }
                }
                return;
            }

            enrollmentState = state;
            enrollmentPanel.hidden = false;
            hint.hidden = true;
            const captured = Math.max(0, Math.min(5, Number(payload.captured) || 0));
            updateEnrollmentRing(payload, state);
            enrollmentProgress.textContent = `${captured}/5`;
            const expectedPose = String(payload.expected_pose || '');
            const stepNumber = Math.min(5, captured + 1);
            enrollmentStep.textContent = state === 'AWAITING_CONFIRMATION'
                ? 'Đã thu đủ 5/5 góc'
                : `Góc ${stepNumber}/5 · ${enrollmentPoseLabels[expectedPose] || 'Đang xác định hướng'}`;
            const dynamicInstruction = window.AI1PoseGuidance && expectedPose
                ? window.AI1PoseGuidance.kioskInstruction(payload, expectedPose, performance.now() - requestStarted)
                : '';
            enrollmentMessage.textContent = state === 'AWAITING_CONFIRMATION'
                ? 'Đã đủ 5 ảnh. Quản lý đang kiểm tra và xác nhận lưu.'
                : (dynamicInstruction || (enrollmentUi
                    ? enrollmentUi.guidanceFor({ ...payload, state, reason: '' })
                    : 'Hãy làm theo hướng dẫn trên màn hình.'));
            if (state === 'ENROLLING') {
                enrollmentScanLock = true;
                if (!previewEnabled) startPreview();
                setStatus('Đang đăng ký khuôn mặt…', 'processing');
            } else if (state === 'AWAITING_CONFIRMATION') {
                enrollmentScanLock = true;
                if (!previewEnabled) startPreview();
                enrollmentMessage.textContent = 'Đã đủ 5 ảnh. Quản lý đang kiểm tra và xác nhận lưu.';
                setStatus('Đã chụp đủ 5 góc · Chờ quản lý xác nhận', 'processing');
            } else if (state === 'MANUAL_FALLBACK') {
                updateEnrollmentRing({}, state);
                enrollmentScanLock = true;
                if (!previewEnabled) startPreview();
                enrollmentMessage.textContent = 'Tự động đã tạm dừng. Quản lý có thể chuyển sang chụp thủ công.';
                setStatus('Cần quản lý tiếp tục đăng ký', 'error');
            } else if (state === 'OFFLINE' || state === 'FAILED' || state === 'EXPIRED') {
                updateEnrollmentRing({}, state);
                enrollmentMessage.textContent = enrollmentUi
                    ? enrollmentUi.guidanceFor({ ...payload, state, reason: '' })
                    : 'Phiên đăng ký đã dừng. Vui lòng báo quản lý.';
                enrollmentScanLock = true;
                setStatus(state === 'OFFLINE' ? 'Camera chưa sẵn sàng' : 'Đăng ký đã tạm dừng', 'error');
            } else if (state === 'COMPLETED') {
                updateEnrollmentRing({}, state);
                enrollmentScanLock = false;
                enrollmentPanel.hidden = true;
                if (lastEnrollmentNotice !== state) {
                    lastEnrollmentNotice = state;
                    finish('success', 'Đăng ký khuôn mặt hoàn tất', 'Đã thu đủ 5 góc.',
                        payload.employee_name ? `Đăng ký hoàn tất: ${payload.employee_name}` : '');
                }
            } else if (state === 'CANCELLED') {
                updateEnrollmentRing({}, state);
                enrollmentScanLock = false;
                enrollmentPanel.hidden = true;
                if (lastEnrollmentNotice !== state) {
                    lastEnrollmentNotice = state;
                    setStatus('Phiên đăng ký đã được hủy.', 'idle');
                    result.textContent = '';
                    result.hidden = true;
                    hint.hidden = true;
                }
            } else if (state === 'FAILED') {
                enrollmentScanLock = false;
            }
        } catch (error) {
            updateEnrollmentRing({}, 'OFFLINE');
            if (error.message === 'AUTH_REQUIRED') {
                enrollmentPanel.hidden = true;
                if (!scanLocked) setStatus('Phiên đăng nhập đã hết hạn', 'offline');
            }
        } finally {
            enrollmentBusy = false;
            window.clearTimeout(enrollmentTimer);
            enrollmentTimer = window.setTimeout(refreshEnrollmentStatus, ENROLLMENT_STATUS_POLL_MS);
        }
    };

    const refreshTouchStatus = async () => {
        if (!deviceReady || document.hidden || touchBusy) return;
        touchBusy = true;
        try {
            const response = await fetch(`/?action=kiosk_touch_status&ts=${Date.now()}`, {
                credentials: 'same-origin', cache: 'no-store',
            });
            const payload = await readJson(response);
            if (response.ok && payload.success && !enrollmentScanLock) {
                const isActive = payload.active === true;
                const triggerId = String(payload.trigger_id || '');
                const touchState = String(payload.state || 'RECOGNIZING');
                if (isActive && triggerId && triggerId !== handledTriggerId) {
                    touchActive = true;
                    activeTriggerId = triggerId;
                    if (touchState === 'RECOGNIZING') {
                        measuringHealth = false;
                        if (!scanLocked) {
                            setStatus('Đã phát hiện chạm tay · Đang nhận diện…', 'processing');
                            result.textContent = '';
                            result.hidden = true;
                            hint.hidden = true;
                            if (!previewEnabled) startPreview();
                        }
                    } else if (touchState === 'RESULT') {
                        if (payload.matched === true) {
                            measuringHealth = true;
                            if (!previewEnabled) startPreview();
                            if (matchedTriggerId !== triggerId) {
                                matchedTriggerId = triggerId;
                                const name = typeof payload.ho_ten === 'string' ? payload.ho_ten.trim() : '';
                                const code = payload.ma_nv
                                    ? `Mã nhân viên: NV${String(payload.ma_nv).padStart(3, '0')} · Giữ yên tay 5–6 giây để đo nhịp tim & SpO₂.`
                                    : 'Giữ yên tay 5–6 giây để đo nhịp tim & SpO₂.';
                                setStatus(
                                    name ? `Đã nhận diện: ${name} · Đang đo sức khỏe…` : 'Đã nhận diện · Đang đo sức khỏe…',
                                    'processing'
                                );
                                result.textContent = code;
                                result.hidden = false;
                                hint.hidden = true;
                            }
                        } else {
                            handledTriggerId = triggerId;
                            measuringHealth = false;
                            matchedTriggerId = '';
                            finish('error', 'Chưa nhận diện được khuôn mặt', 'Vui lòng nhìn thẳng camera và thử lại.');
                        }
                    } else if (touchState === 'COMPLETED') {
                        handledTriggerId = triggerId;
                        measuringHealth = false;
                        matchedTriggerId = '';
                        const name = typeof payload.ho_ten === 'string' ? payload.ho_ten.trim() : '';
                        const vitals = (typeof payload.bpm === 'number' && typeof payload.spo2 === 'number')
                            ? `Nhịp tim: ${payload.bpm} BPM · SpO₂: ${Number(payload.spo2).toFixed(1)}%.`
                            : '';
                        const fatigueText = (typeof payload.fatigue_label === 'string' && payload.fatigue_label.trim())
                            ? `Trạng thái: ${payload.fatigue_label.trim()}.`
                            : '';
                        const isVitalsWarning = typeof payload.vitals_warning === 'boolean'
                            ? payload.vitals_warning
                            : payload.health_status === 'WARNING' && payload.fatigue_status !== 'Fatigue';
                        const attAction = String(payload.attendance_action || '');
                        const attMsg = typeof payload.attendance_message === 'string' ? payload.attendance_message.trim() : '';
                        const shiftPart = payload.shift_name ? ` (${payload.shift_name})` : '';
                        let tone = 'success';
                        let title = 'Hoàn tất đo sức khỏe';
                        if (isVitalsWarning) {
                            tone = 'error';
                            title = 'Cảnh báo sức khỏe chưa ổn định';
                        } else if (payload.fatigue_status === 'Fatigue') {
                            tone = 'error';
                            title = 'Cảnh báo mệt mỏi';
                        } else if (attAction === 'CHECK_IN') {
                            title = `Chấm công vào thành công${shiftPart}`;
                        } else if (attAction === 'CHECK_OUT') {
                            title = `Chấm công ra thành công${shiftPart}`;
                        } else if (attAction === 'NO_SHIFT') {
                            tone = 'error';
                            title = 'Chưa có ca làm việc phù hợp';
                        } else if (attAction === 'ALREADY_RECORDED') {
                            tone = 'preview';
                            title = 'Đã ghi nhận chấm công trước đó';
                        }
                        const detail = [attMsg, vitals, fatigueText].filter(Boolean).join(' ');
                        const greeting = name
                            ? (attAction === 'CHECK_OUT' ? `Hẹn gặp lại, ${name}!` : `Xin chào, ${name}!`)
                            : '';
                        finish(tone, title, detail, greeting, 3200);
                    }
                } else if (!isActive && touchActive) {
                    touchActive = false;
                    measuringHealth = false;
                    matchedTriggerId = '';
                    if (!scanLocked) enterStandby();
                }
            }
        } catch {
            // Ignore transient polling errors; next tick retries.
        } finally {
            touchBusy = false;
            window.clearTimeout(touchTimer);
            touchTimer = window.setTimeout(refreshTouchStatus, TOUCH_STATUS_POLL_MS);
        }
    };

    const schedulePreview = (delay = 180) => {
        window.clearTimeout(previewTimer);
        if (!previewEnabled || document.hidden || previewBusy) return;
        previewTimer = window.setTimeout(loadPreviewFrame, delay);
    };

    const loadPreviewFrame = async () => {
        if (!previewEnabled || document.hidden || previewBusy) return;
        previewBusy = true;
        previewRequest = new AbortController();
        try {
            const response = await fetch(`/?action=kiosk_camera_frame&ts=${Date.now()}`, {
                credentials: 'same-origin', cache: 'no-store', signal: previewRequest.signal,
            });
            const contentType = response.headers.get('content-type') || '';
            if (!response.ok || !contentType.includes('image/jpeg')) {
                if (response.redirected) throw new Error('AUTH_REQUIRED');
                let message = '';
                if (contentType.includes('application/json')) {
                    try {
                        const payload = await response.json();
                        message = payload.message || '';
                    } catch {
                        // Use the local camera diagnostic below.
                    }
                }
                throw new Error(message || 'Không nhận được hình ảnh từ camera. Hãy thử kết nối lại.');
            }
            const blob = await response.blob();
            if (!previewEnabled) return;
            if (!blob.size) throw new Error('Camera chưa gửi được hình ảnh. Hãy thử kết nối lại.');
            const nextUrl = URL.createObjectURL(blob);
            const previousUrl = previewObjectUrl;
            await new Promise((resolve) => {
                camera.onload = () => {
                    previewObjectUrl = nextUrl;
                    if (previousUrl) URL.revokeObjectURL(previousUrl);
                    cameraAvailable = true;
                    cameraWrap.style.setProperty('--frame-ratio', String(camera.naturalWidth / camera.naturalHeight));
                    camera.hidden = false;
                    resultFrame.hidden = true;
                    cameraEmpty.hidden = true;
                    hint.textContent = defaultHint;
                    if (!scanLocked && !measuringHealth && status.dataset.state === 'offline') {
                        setStatus(touchActive ? 'Đang nhận diện…' : 'Nhìn vào camera', touchActive ? 'processing' : 'idle');
                    }
                    if (!touchToWake && !scanLocked) scheduleAutoScan(500);
                    resolve();
                };
                camera.onerror = () => {
                    cameraAvailable = false;
                    URL.revokeObjectURL(nextUrl);
                    camera.hidden = true;
                    cameraEmpty.hidden = false;
                    cameraEmpty.textContent = 'Không thể đọc hình ảnh từ camera. Hãy thử kết nối lại.';
                    hint.textContent = 'Thử kết nối lại hoặc báo quản lý.';
                    hint.hidden = false;
                    if (!scanLocked) setStatus('Camera chưa sẵn sàng', 'offline');
                    resolve();
                };
                camera.src = nextUrl;
            });
        } catch (error) {
            if (error.name !== 'AbortError' && previewEnabled) {
                cameraAvailable = false;
                camera.hidden = true;
                cameraEmpty.hidden = false;
                cameraEmpty.textContent = error.message === 'AUTH_REQUIRED'
                    ? 'Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.'
                    : userFacingMessage(error.message, 'Camera chưa sẵn sàng. Vui lòng thử lại.');
                hint.textContent = error.message === 'AUTH_REQUIRED'
                    ? 'Đăng nhập lại để tiếp tục chấm công.'
                    : 'Thử kết nối lại hoặc báo quản lý.';
                hint.hidden = false;
                if (!scanLocked) setStatus(error.message === 'AUTH_REQUIRED'
                    ? 'Phiên đăng nhập đã hết hạn' : 'Camera chưa sẵn sàng', 'offline');
            }
        } finally {
            previewBusy = false;
            previewRequest = null;
            schedulePreview(status.dataset.state === 'offline' ? 900 : 180);
        }
    };

    const startPreview = () => {
        if (!deviceReady || document.hidden) return;
        cameraAvailable = false;
        previewEnabled = true;
        camera.hidden = true;
        resultFrame.hidden = true;
        cameraEmpty.hidden = false;
        cameraEmpty.textContent = 'Đang kết nối camera...';
        schedulePreview(0);
    };

    const stopPreview = () => {
        previewEnabled = false;
        window.clearTimeout(previewTimer);
        previewTimer = null;
        if (previewRequest) previewRequest.abort();
    };

    const finish = (state, title, details = '', greeting = '', durationMs) => {
        window.clearTimeout(enrollmentTimer);
        setStatus(title, state);
        status.hidden = true;
        result.textContent = '';
        result.hidden = true;
        hint.hidden = true;
        scanLocked = true;
        resultUi?.show({ state, titleText: title, greetingText: greeting, messageText: details, durationMs });
    };

    const readJson = async (response) => {
        const contentType = response.headers.get('content-type') || '';
        if (response.redirected) {
            throw new Error('AUTH_REQUIRED');
        }
        if (!contentType.includes('application/json')) {
            throw new Error(response.status >= 500 ? 'SERVER_OFFLINE' : 'INVALID_RESPONSE');
        }
        // Keep structured 4xx/5xx payloads so callers can distinguish camera,
        // AI1 model, and gallery failures instead of collapsing them to OFFLINE.
        return response.json();
    };

    const wait = (milliseconds) => new Promise((resolve) => window.setTimeout(resolve, milliseconds));

    const pollRecognition = async (sessionId, timeoutSeconds) => {
        const configuredTimeout = Number(timeoutSeconds);
        const sessionTimeout = Number.isFinite(configuredTimeout)
            ? Math.min(60, Math.max(8.5, configuredTimeout)) : 20;
        // Give the backend watchdog and the final status request time to settle.
        const deadline = Date.now() + (sessionTimeout + 3) * 1000;
        while (Date.now() < deadline) {
            const response = await fetch(`/?action=kiosk_recognition_status&session_id=${encodeURIComponent(sessionId)}`, {
                credentials: 'same-origin', cache: 'no-store',
            });
            const payload = await readJson(response);
            if (!response.ok || !payload.success) throw new Error('RECOGNITION_UNAVAILABLE');
            if (payload.state === 'COMPLETED' || payload.state === 'ABORTED') return payload;
            setStatus('Đang nhận diện…', 'processing');
            await wait(180);
        }
        throw new Error('RECOGNITION_TIMEOUT');
    };

    const recordAttendance = async (sessionId) => {
        const body = new URLSearchParams({
            _csrf_token: csrfToken,
            session_id: sessionId,
            device_id: deviceId,
        });
        const response = await fetch('/?action=kiosk_record_attendance', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
            body,
            credentials: 'same-origin', cache: 'no-store',
        });
        return { response, payload: await readJson(response) };
    };

    const presentAttendance = (payload) => {
        const employeeName = typeof payload.employee_name === 'string' && payload.employee_name.trim()
            ? payload.employee_name.trim()
            : '';
        switch (payload.state) {
            case 'SUCCESS': {
                const isCheckin = payload.action === 'checkin';
                const actionText = isCheckin ? 'giờ vào' : 'giờ ra';
                const details = `Mã nhân viên: ${payload.employee_id}. Đã ghi nhận ${actionText}${payload.time ? ` lúc ${payload.time}` : ''}.`;
                finish('success', 'Đã ghi nhận chấm công', details,
                    employeeName ? `Chào mừng, ${employeeName}!` : '');
                break;
            }
            case 'UNKNOWN':
                finish('unknown', 'Chưa nhận diện được', 'Vui lòng đứng trước camera và thử lại.');
                break;
            case 'ACTIVE_SESSION':
                scanLocked = false;
                setStatus('Bạn đang trong ca làm việc', 'idle');
                result.textContent = 'Hệ thống tự xác định lượt tiếp theo theo lịch ca.';
                result.hidden = false;
                hint.hidden = true;
                scheduleAutoScan(1800);
                break;
            case 'WAITING_FOR_SHIFT':
                scanLocked = false;
                setStatus('Đang chờ ca tiếp theo', 'idle');
                result.textContent = 'Chưa đến thời điểm của ca tiếp theo.';
                result.hidden = false;
                hint.hidden = true;
                scheduleAutoScan(3000);
                break;
            case 'ALREADY_COMPLETED':
                scanLocked = false;
                setStatus('Đã hoàn tất các ca hôm nay', 'idle');
                result.textContent = 'Hệ thống tiếp tục chờ lịch ca tiếp theo.';
                result.hidden = false;
                hint.hidden = true;
                scheduleAutoScan(5000);
                break;
            case 'PRESENCE_HELD':
                finish('idle', 'Lượt này đã được ghi nhận', 'Hãy rời khỏi khung hình trước khi chấm công lượt tiếp theo.',
                    employeeName ? `Xin chào, ${employeeName}!` : '');
                break;
            case 'OFFLINE':
                finish('offline', payload.code === 'CAMERA_SOURCE_UNAVAILABLE' ? 'Camera chưa sẵn sàng' : 'Không kết nối được hệ thống',
                    userFacingMessage(payload.message, 'Chưa ghi nhận chấm công. Vui lòng thử lại.'),
                    employeeName ? `Xin chào, ${employeeName}!` : '');
                break;
            default: {
                const identified = Boolean(employeeName);
                finish('error', identified ? 'Chưa thể ghi nhận chấm công' : 'Vui lòng thử lại',
                    userFacingMessage(payload.message, 'Chưa ghi được chấm công. Vui lòng thử lại.'),
                    identified ? `Xin chào, ${employeeName}!` : '');
            }
        }
    };

    const presentRecognitionFailure = (recognition) => {
        const payload = recognition.result || {};
        if ((payload.reason || '') === 'UNKNOWN') {
            finish('unknown', 'Chưa nhận diện được', 'Vui lòng đứng trước camera và thử lại.');
            return;
        }
        const messages = {
            NO_FACE: 'Không thấy khuôn mặt. Hãy nhìn vào camera và thử lại.',
            MULTIPLE_FACES: 'Chỉ để một người trước camera rồi thử lại.',
            BLUR: 'Ảnh chưa rõ. Hãy đứng yên và thử lại.',
            STALE_FRAME: 'Camera chưa gửi được khung hình mới. Vui lòng thử lại.',
            CAMERA_TIMEOUT: 'Không nhận được hình từ camera. Vui lòng thử lại.',
            INCONSISTENT_FACES: 'Ba khung hình chưa nhất quán. Vui lòng thử lại.',
            MODEL_UNAVAILABLE: 'Dịch vụ nhận diện chưa sẵn sàng. Vui lòng báo quản lý.',
            GALLERY_UNAVAILABLE: 'Dữ liệu khuôn mặt chưa sẵn sàng. Vui lòng báo quản lý.',
        };
        finish('error', 'Vui lòng thử lại', messages[payload.retry_reason] || 'Chưa nhận diện được ổn định. Vui lòng thử lại.');
    };

    const runScan = async () => {
        if (!deviceReady || scanLocked || enrollmentScanLock || document.hidden) return;
        if (!cameraAvailable) {
            cameraEmpty.hidden = false;
            cameraEmpty.textContent = 'Camera chưa sẵn sàng. Vui lòng thử lại hoặc báo quản lý.';
            hint.hidden = true;
            hint.textContent = 'Thử kết nối lại hoặc báo quản lý.';
            setStatus('Camera chưa sẵn sàng', 'offline');
            return;
        }
        scanLocked = true;
        resultUi?.hide();
        camera.hidden = false;
        resultFrame.hidden = true;
        result.hidden = true;
        hint.hidden = true;
        setStatus('Đang nhận diện…', 'processing');
        cameraEmpty.hidden = true;

        try {
            const { response: startResponse, payload: start } = await window.KioskAiStart.startRecognition({
                fetchImpl: window.fetch.bind(window),
                readJson,
                csrfToken,
                onPreparing: (attempt, total) => {
                    setStatus('Đang kết nối với hệ thống nhận diện…', 'processing');
                },
            });
            if (!startResponse.ok || !start.success || !/^[a-f0-9]{32}$/.test(start.session_id || '')) {
                if (start.code === 'CAMERA_SOURCE_UNAVAILABLE') throw new Error('CAMERA_SOURCE_UNAVAILABLE');
                if (start.code === 'AI1_UNAVAILABLE' || start.code === 'AI1_MODEL_UNAVAILABLE') {
                    throw new Error('AI1_UNAVAILABLE');
                }
                if (start.code === 'AI1_GALLERY_UNAVAILABLE') throw new Error('AI1_GALLERY_UNAVAILABLE');
                if (start.code === 'AI1_BUSY') throw new Error('AI1_BUSY');
                if (startResponse.status >= 500) throw new Error('SERVER_OFFLINE');
                throw new Error(start.message || 'START_FAILED');
            }

            const recognition = await pollRecognition(start.session_id, start.timeout_seconds);
            const recognitionResult = recognition.result || {};
            if (recognition.state !== 'COMPLETED' || recognitionResult.recognized !== true) {
                presentRecognitionFailure(recognition);
                return;
            }
            if (recognition.presence_blocked) {
                presentAttendance({
                    state: 'PRESENCE_HELD',
                    employee_id: recognitionResult.ma_nv,
                    employee_name: recognitionResult.ho_ten,
                });
                return;
            }
            if (!autoPilot) {
                const employeeName = typeof recognitionResult.ho_ten === 'string' ? recognitionResult.ho_ten.trim() : '';
                const employeeCode = recognitionResult.ma_nv ? `Mã nhân viên: NV${String(recognitionResult.ma_nv).padStart(3, '0')}.` : '';
                finish('preview', 'Đã nhận diện · Chưa ghi chấm công', employeeCode, employeeName ? `Xin chào, ${employeeName}!` : '');
                return;
            }
            setStatus('Đang ghi nhận giờ công…', 'processing');
            const { response, payload } = await recordAttendance(start.session_id);
            if (!response.ok && response.status >= 500) {
                presentAttendance({ state: 'OFFLINE', message: payload.message || 'Máy chủ chưa ghi được lượt này.', employee_name: recognitionResult.ho_ten });
                return;
            }
            presentAttendance(payload);
        } catch (error) {
            const authExpired = error.message === 'AUTH_REQUIRED';
            const cameraOffline = error.message === 'CAMERA_SOURCE_UNAVAILABLE';
            const aiPreparing = error.message === 'AI1_PREPARING';
            const galleryUnavailable = error.message === 'AI1_GALLERY_UNAVAILABLE';
            const aiBusy = error.message === 'AI1_BUSY';
            const aiOffline = error.message === 'AI1_UNAVAILABLE'
                || error.message === 'SERVER_OFFLINE' || error.message === 'RECOGNITION_UNAVAILABLE';
            const offline = cameraOffline || aiOffline;
            const title = authExpired ? 'Phiên đăng nhập đã hết hạn'
                    : cameraOffline ? 'Camera chưa sẵn sàng'
                    : aiOffline ? 'Dịch vụ nhận diện chưa sẵn sàng'
                        : aiPreparing ? 'Đang chuẩn bị nhận diện…'
                            : galleryUnavailable ? 'Dữ liệu khuôn mặt chưa sẵn sàng'
                                : aiBusy ? 'Hệ thống đang bận' : 'Vui lòng thử lại';
            finish(authExpired || offline ? 'offline' : (aiPreparing || aiBusy ? 'processing' : 'error'), title,
                authExpired ? 'Đăng nhập lại để tiếp tục chấm công.'
                    : cameraOffline ? 'Không nhận được hình ảnh từ camera. Chấm công đã tạm dừng.'
                        : error.message === 'AI1_UNAVAILABLE'
                            ? 'Dịch vụ nhận diện chưa sẵn sàng. Vui lòng thử lại hoặc báo quản lý.'
                            : aiPreparing ? 'Hệ thống đang chuẩn bị nhận diện. Vui lòng thử lại sau.'
                                : galleryUnavailable ? 'Dữ liệu khuôn mặt chưa sẵn sàng. Không thể bắt đầu nhận diện.'
                                    : aiBusy ? 'Camera đang được sử dụng. Vui lòng chờ trong giây lát.'
                                        : aiOffline ? 'Dịch vụ nhận diện chưa sẵn sàng. Vui lòng báo quản lý.'
                    : (error.message === 'START_FAILED'
                        ? 'Không thể bắt đầu lượt quét. Vui lòng thử lại.'
                        : userFacingMessage(error.message, 'Chưa ghi nhận chấm công. Vui lòng thử lại.')));
        }
    };

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            stopPreview();
            window.clearTimeout(enrollmentTimer);
            window.clearTimeout(touchTimer);
            window.clearTimeout(autoScanTimer);
            autoScanTimer = null;
        } else if (!scanLocked && deviceReady) {
            if (!touchToWake || enrollmentScanLock || touchActive) {
                startPreview();
            } else {
                enterStandby();
            }
            void refreshEnrollmentStatus();
            if (touchToWake) void refreshTouchStatus();
        }
    });
    window.addEventListener('pagehide', () => {
        stopPreview();
        resultUi?.hide();
        window.clearTimeout(enrollmentTimer);
        window.clearTimeout(touchTimer);
        window.clearTimeout(autoScanTimer);
        autoScanTimer = null;
        enrollmentTimer = null;
        touchTimer = null;
    });

    updateClock();
    window.setInterval(updateClock, 1000);
    if (deviceReady) {
        if (touchToWake) {
            enterStandby();
            void refreshTouchStatus();
        } else {
            startPreview();
        }
        void refreshEnrollmentStatus();
    }
})();
