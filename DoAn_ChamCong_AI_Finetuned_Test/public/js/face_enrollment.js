(() => {
    const root = document.querySelector('[data-face-enrollment]');
    if (!root) return;

    const employeeId = root.dataset.employeeId;
    const csrfToken = root.dataset.csrf;
    const sampleCount = Number(root.dataset.faceCount || 0);
    const section = root.closest('.face-management');
    const startButton = section.querySelector('[data-face-start]');
    const dialogCloseButton = root.querySelector('[data-face-dialog-close]');
    const deleteButton = section.querySelector('[data-face-delete]');
    const deviceSelect = section.querySelector('[data-face-device]');
    const modeSelect = section.querySelector('[data-face-mode]');
    const cancelButton = root.querySelector('[data-face-cancel]');
    const completeButton = root.querySelector('[data-face-complete]');
    const captureButton = root.querySelector('[data-face-capture]');
    const manualFallbackButton = root.querySelector('[data-face-manual-fallback]');
    const terminalLink = root.querySelector('[data-face-terminal-link]');
    const camera = root.querySelector('[data-face-camera]');
    const cameraEmpty = root.querySelector('[data-face-camera-empty]');
    const cameraRetryButton = root.querySelector('[data-face-camera-retry]');
    const cameraWrap = root.querySelector('.face-enrollment-camera-wrap');
    const stepLabel = root.querySelector('[data-face-step]');
    const feedback = root.querySelector('[data-face-feedback]');
    const poseList = root.querySelector('[data-face-pose-list]');
    const guide = root.querySelector('[data-face-guide]');
    const thumbnails = [...root.querySelectorAll('[data-pose-thumb]')];
    const enrollmentUi = window.AI1EnrollmentUI;
    const result = section.querySelector('[data-face-result]');
    const poses = [
        { key: 'frontal', label: 'Chính diện' },
        { key: 'left', label: 'Nghiêng trái' },
        { key: 'right', label: 'Nghiêng phải' },
        { key: 'up', label: 'Ngẩng nhẹ' },
        { key: 'down', label: 'Cúi nhẹ' },
    ];
    const poseName = (key) => poses.find((pose) => pose.key === key)?.label || ({
        no_face: 'Không có khuôn mặt',
        multiple_faces: 'Có nhiều khuôn mặt',
        unknown: 'Chưa xác định',
        between: 'Chưa đúng hướng',
    }[key] || key || 'Chưa xác định');

    let captured = 0;
    let running = false;
    let busy = false;
    let poseTimer = null;
    let frameTimer = null;
    let cameraEnabled = false;
    let cameraFetchBusy = false;
    let cameraRetryDelay = 1500;
    let cameraObjectUrl = null;
    let activeMode = 'AUTO';
    let duplicateCheckStatus = null;
    let demoDuplicateBypassAvailable = false;
    let enrollmentSessionOpen = false;
    let startRequestPending = false;
    let completeBusy = false;

    const stopPosePolling = () => {
        running = false;
        if (poseTimer !== null) {
            window.clearInterval(poseTimer);
            poseTimer = null;
        }
    };

    const post = async (action, values = {}) => {
        const body = new URLSearchParams({ _csrf_token: csrfToken, ...values });
        const response = await fetch(`/?action=${action}&id=${encodeURIComponent(employeeId)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
            body,
            credentials: 'same-origin',
            cache: 'no-store',
        });
        let payload;
        try {
            payload = await response.json();
        } catch {
            throw new Error('Phản hồi từ máy chủ không hợp lệ.');
        }
        if (!response.ok && !payload.message) {
            throw new Error('Không thể hoàn tất yêu cầu.');
        }
        return { response, payload };
    };

    const cancelOpenEnrollmentSession = async ({ discardCompleted = false } = {}) => {
        const { response, payload } = await post('face_enrollment_cancel',
            discardCompleted ? { discard_completed: '1' } : {});
        if (!response.ok || !payload.success) {
            throw new Error(friendlyMessage(payload.message, 'Không thể hủy phiên đăng ký. Vui lòng thử lại.'));
        }
        enrollmentSessionOpen = false;
    };

    const releaseEnrollmentSessionOnPageExit = () => {
        if (!enrollmentSessionOpen) return;
        stopPosePolling();
        // A completed five-pose batch is already held in the PHP session. Keep it
        // available for confirmation/recovery instead of cancelling it on reload.
        if (captured >= poses.length) return;
        enrollmentSessionOpen = false;
        const url = `/?action=face_enrollment_cancel&id=${encodeURIComponent(employeeId)}`;
        const body = new URLSearchParams({ _csrf_token: csrfToken }).toString();
        const queued = navigator.sendBeacon
            && navigator.sendBeacon(url, new Blob([body], {
                type: 'application/x-www-form-urlencoded;charset=UTF-8',
            }));
        if (!queued) {
            fetch(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
                body,
                credentials: 'same-origin',
                cache: 'no-store',
                keepalive: true,
            }).catch(() => {});
        }
    };

    window.addEventListener('pagehide', releaseEnrollmentSessionOnPageExit);

    const showResult = (message, kind = 'info') => {
        result.textContent = message;
        result.className = `notice face-enrollment-result notice--${kind}`;
        result.hidden = false;
    };

    const friendlyMessage = (message, fallback) => {
        const text = typeof message === 'string' ? message.trim() : '';
        if (!text) return fallback;
        return /threshold|calibration|gallery|embedding|buffalo|arcface|fine.?tuned|onnx|512d|vector|database|mariadb|mysql|sql server|odbc|sha.?256|\bAI\b|\bmodel\b|\bAI1\b|127\.0\.0\.1:\d+/i.test(text)
            ? fallback
            : text;
    };

    const duplicateUnavailableReason = (reason) => ({
        THRESHOLD_NOT_CALIBRATED: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        THRESHOLD_MISSING: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        THRESHOLD_INVALID: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        THRESHOLD_NOT_VALIDATED: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        CALIBRATION_REPORT_MISSING: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        CALIBRATION_REPORT_INVALID: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        CALIBRATION_DATA_INSUFFICIENT: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        CALIBRATION_TARGETS_NOT_MET: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        CALIBRATION_CONFIG_MISMATCH: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        MODEL_MISMATCH: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        AGGREGATION_MISMATCH: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        INCOMPLETE_GALLERY: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        GALLERY_UNAVAILABLE: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        GALLERY_ENROLLMENT_LOCK_UNAVAILABLE: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        INVALID_OR_UNREADABLE_EMBEDDING: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        INVALID_GALLERY_DIMENSION: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
        INVALID_GALLERY_IDENTITY: 'chưa thể kiểm tra khuôn mặt trùng an toàn.',
    }[reason] || '');

    const canSaveCurrentBatch = () => duplicateCheckStatus === 'CLEAR'
        || (demoDuplicateBypassAvailable && duplicateCheckStatus === 'CHECK_UNAVAILABLE');

    const renderDuplicateCheck = (check, demoBypassEnabled = false) => {
        duplicateCheckStatus = check?.status || 'CHECK_UNAVAILABLE';
        const demoReasonAllowed = check?.reason === 'THRESHOLD_NOT_CALIBRATED';
        demoDuplicateBypassAvailable = Boolean(
            demoBypassEnabled && duplicateCheckStatus === 'CHECK_UNAVAILABLE' && demoReasonAllowed
        );
        completeButton.disabled = !canSaveCurrentBatch();

        if (duplicateCheckStatus === 'CLEAR') {
            guide.dataset.state = 'ready';
            feedback.textContent = 'Không phát hiện khuôn mặt trùng. Có thể lưu 5 ảnh.';
            completeButton.title = feedback.textContent;
            return;
        }

        if (duplicateCheckStatus === 'SUSPECTED_DUPLICATE') {
            const candidateId = Number(check.candidate_id);
            const employeeCode = Number.isInteger(candidateId) && candidateId > 0
                ? 'NV' + String(candidateId).padStart(3, '0')
                : 'nhân viên khác';
            const candidateName = check.candidate_name ? ' · ' + check.candidate_name : '';
            guide.dataset.state = 'fail';
            feedback.textContent = 'Phát hiện khuôn mặt có khả năng trùng với nhân viên '
                + employeeCode + candidateName + '. Vui lòng kiểm tra trước khi đăng ký; lưu đang bị chặn.';
            completeButton.title = feedback.textContent;
            return;
        }

        if (demoDuplicateBypassAvailable) {
            guide.dataset.state = 'warning';
            feedback.textContent = 'Chế độ thử nghiệm: chưa thể kiểm tra khuôn mặt trùng. Cần xác nhận trước khi tiếp tục lưu.';
            completeButton.title = feedback.textContent;
            return;
        }

        const detail = duplicateUnavailableReason(check?.reason);
        guide.dataset.state = 'fail';
        feedback.textContent = 'Chưa thể kiểm tra khuôn mặt trùng an toàn. Các ảnh vẫn được giữ; thao tác lưu đang tạm dừng. '
            + (detail ? 'Vui lòng liên hệ quản trị viên.' : '');
        completeButton.title = feedback.textContent;
    };

    const showCompletedReview = (duplicateCheck, demoBypassEnabled = false) => {
        if (cameraWrap) cameraWrap.hidden = true;
        setCamera(false);
        if (cameraEmpty) cameraEmpty.hidden = true;
        captureButton.hidden = true;
        manualFallbackButton.hidden = true;
        terminalLink.hidden = true;
        cancelButton.hidden = false;
        completeButton.hidden = false;
        renderDuplicateCheck(duplicateCheck, demoBypassEnabled);
    };

    const renderStep = () => {
        const step = poses[captured];
        stepLabel.textContent = step
            ? `Bước ${captured + 1}/5 · ${step.label}`
            : 'Đã hoàn tất 5/5 góc';
        [...poseList.children].forEach((item, index) => {
            item.classList.toggle('is-complete', index < captured);
            item.classList.toggle('is-active', index === captured && captured < poses.length);
        });
        thumbnails.forEach((figure, index) => {
            const image = figure.querySelector('img');
            figure.classList.toggle('is-complete', index < captured);
            if (index >= captured) image.removeAttribute('src');
        });
    };

    const showCapturedThumbnail = (index) => {
        const figure = thumbnails[index];
        const image = figure?.querySelector('img');
        if (!image) return;
        image.src = `/?action=face_enrollment_preview&id=${encodeURIComponent(employeeId)}&index=${index}&ts=${Date.now()}`;
        figure.classList.add('is-complete');
    };

    const showCapturedThumbnails = (previous, current, complete = false) => {
        const indexes = enrollmentUi
            ? enrollmentUi.thumbnailIndexesToLoad(previous, current, activeMode, complete)
            : (complete ? Array.from({ length: Math.max(0, Math.min(5, current)) }, (_value, index) => index) : []);
        indexes.forEach(showCapturedThumbnail);
    };

    const scheduleCameraRefresh = (delay) => {
        window.clearTimeout(frameTimer);
        frameTimer = cameraEnabled ? window.setTimeout(refreshCameraFrame, delay) : null;
    };

    const explainCameraError = (message) => {
        camera.hidden = true;
        cameraEmpty.hidden = false;
        cameraEmpty.textContent = friendlyMessage(message, 'Camera chưa sẵn sàng. Hãy thử kết nối lại hoặc báo quản trị viên.');
        if (cameraRetryButton) cameraRetryButton.hidden = false;
        cameraRetryDelay = Math.min(Math.max(cameraRetryDelay * 2, 1500), 8000);
        scheduleCameraRefresh(cameraRetryDelay);
    };

    const refreshCameraFrame = async () => {
        if (!cameraEnabled || cameraFetchBusy) return;
        cameraFetchBusy = true;
        try {
            const response = await fetch(`/?action=face_camera_frame&ts=${Date.now()}`, {
                credentials: 'same-origin',
                cache: 'no-store',
                headers: { Accept: 'image/jpeg, application/json' },
            });
            if (!cameraEnabled) return;
            if (!response.ok) {
                let message = `Không thể nhận hình ảnh từ camera (${response.status}).`;
                try {
                    const payload = await response.json();
                    if (payload.message) message = payload.message;
                } catch { /* Keep the HTTP status as the diagnostic. */ }
                throw new Error(message);
            }
            const contentType = (response.headers.get('content-type') || '').toLowerCase();
            if (contentType.includes('text/html')) {
                throw new Error('Phiên Admin đã hết hạn hoặc chưa đăng nhập; hãy đăng nhập lại rồi thử kết nối camera.');
            }
            if (!contentType.includes('image/jpeg')) {
                throw new Error('Camera chưa gửi được hình ảnh hợp lệ. Hãy thử kết nối lại.');
            }
            const blob = await response.blob();
            if (!blob.size) throw new Error('Camera chưa gửi được hình ảnh. Hãy thử kết nối lại.');
            const nextUrl = URL.createObjectURL(blob);
            const previousUrl = cameraObjectUrl;
            camera.onload = () => {
                if (previousUrl) URL.revokeObjectURL(previousUrl);
                cameraObjectUrl = nextUrl;
                if (!cameraEnabled) {
                    URL.revokeObjectURL(nextUrl);
                    cameraObjectUrl = null;
                    return;
                }
                camera.hidden = false;
                cameraEmpty.hidden = true;
                if (cameraRetryButton) cameraRetryButton.hidden = true;
                cameraRetryDelay = 750;
                scheduleCameraRefresh(250);
            };
            camera.onerror = () => {
                URL.revokeObjectURL(nextUrl);
                if (!cameraEnabled) return;
                if (cameraObjectUrl === nextUrl) cameraObjectUrl = null;
                explainCameraError('Đã nhận hình ảnh nhưng trình duyệt không mở được. Hãy thử kết nối lại.');
            };
            camera.src = nextUrl;
        } catch (error) {
            if (!cameraEnabled) return;
            explainCameraError(error instanceof Error ? error.message : 'Không thể đọc frame từ Camera Relay.');
        } finally {
            cameraFetchBusy = false;
        }
    };

    const setCamera = (enabled) => {
        cameraEnabled = Boolean(enabled);
        window.clearTimeout(frameTimer);
        frameTimer = null;
        if (!cameraEnabled) {
            camera.hidden = true;
            cameraEmpty.hidden = false;
            if (cameraRetryButton) cameraRetryButton.hidden = true;
            camera.removeAttribute('src');
            if (cameraObjectUrl) URL.revokeObjectURL(cameraObjectUrl);
            cameraObjectUrl = null;
            return;
        }
        camera.hidden = true;
        cameraEmpty.hidden = false;
        cameraEmpty.textContent = 'Đang kết nối camera...';
        if (cameraRetryButton) cameraRetryButton.hidden = true;
        cameraRetryDelay = 750;
        void refreshCameraFrame();
    };

    if (cameraRetryButton) {
        cameraRetryButton.addEventListener('click', () => {
            if (!cameraEnabled) return;
            window.clearTimeout(frameTimer);
            cameraRetryDelay = 750;
            void refreshCameraFrame();
        });
    }
    const inspectPose = async () => {
        if (!running || busy) return;
        busy = true;
        try {
            const { response, payload } = await post('face_enrollment_pose');
            if (!response.ok || !payload.success) {
                guide.dataset.state = 'fail';
                const stable = Number(payload.stable_frame_count || 0);
                const required = Number(payload.stable_frames_required || (activeMode === 'AUTO' ? 5 : 8));
                const detected = poseName(payload.current_pose);
                const quality = payload.quality_ok === false ? 'Ảnh chưa đạt yêu cầu' : 'Đang kiểm tra ảnh';
                feedback.textContent = `${poses[captured]?.label || 'Hướng hiện tại'} · phát hiện ${detected} · ${quality} · ${friendlyMessage(payload.reason || payload.message, 'Chưa thể kiểm tra ảnh. Vui lòng thử lại.')}`;
                return;
            }
            const newCaptured = Number(payload.captured ?? captured);
            if (newCaptured !== captured) {
                const previous = captured;
                captured = newCaptured;
                renderStep();
                showCapturedThumbnails(previous, newCaptured, false);
            }

            if (payload.state === 'MANUAL_FALLBACK') {
                stopPosePolling();
                guide.dataset.state = 'fail';
                captureButton.hidden = true;
                manualFallbackButton.hidden = false;
                completeButton.hidden = true;
                feedback.textContent = `${friendlyMessage(payload.reason, 'Chụp tự động đã tạm dừng.')} Bạn có thể tiếp tục chụp từng hướng.`;
                return;
            }

            if (payload.complete || payload.state === 'AWAITING_CONFIRMATION' || captured >= poses.length) {
                // AUTO samples are copied from the AI worker into the PHP session
                // only after all five have passed validation. Reload every indexed
                // image now that hydrateAutoSamples() has completed.
                showCapturedThumbnails(captured, captured, true);
                stopPosePolling();
                guide.dataset.state = 'ready';
                showCompletedReview(payload.duplicate_check, payload.demo_duplicate_bypass_enabled);
                return;
            }

            if (payload.auto_captured) {
                guide.dataset.state = 'ready';
                feedback.textContent = `${payload.instruction || 'Đã tự động chụp.'} Bước ${captured + 1}/5 · ${poses[captured].label}`;
                return;
            }

            const stable = Number(payload.stable_frame_count || 0);
            const required = Number(payload.stable_frames_required || (activeMode === 'AUTO' ? 5 : 8));
            const instruction = payload.instruction || 'Đang kiểm tra hướng khuôn mặt.';
            const expected = poses[captured]?.label || 'Hoàn tất 5 góc';
            const detected = poseName(payload.current_pose);
            const quality = activeMode === 'MANUAL'
                ? (payload.ready ? 'Ảnh đạt yêu cầu' : 'Ảnh chưa đạt yêu cầu')
                : 'Đang chụp tự động';
            guide.dataset.state = payload.ready ? 'ready' : 'adjust';
            if (activeMode === 'MANUAL') {
                captureButton.hidden = !(payload.ready && stable >= required);
                feedback.textContent = `${payload.ready ? 'Sẵn sàng chụp' : 'Chưa sẵn sàng'} · ${expected} · phát hiện ${detected} · ${quality} · ${instruction}`;
            } else {
                captureButton.hidden = true;
                feedback.textContent = `${expected} · ${quality} · ${instruction || 'Đang thu mẫu tự động.'} · mẫu ${captured}/5`;
            }
        } catch (error) {
            guide.dataset.state = 'fail';
                feedback.textContent = `Chưa sẵn sàng · ${friendlyMessage(error.message, 'Vui lòng thử lại hoặc báo quản lý.')}`;
        } finally {
            busy = false;
        }
    };

    const startPosePolling = (mode) => {
        stopPosePolling();
        activeMode = mode;
        running = true;
        poseTimer = window.setInterval(() => { void inspectPose(); }, mode === 'AUTO' ? 350 : 150);
        void inspectPose();
    };

    const beginEnrollment = async (mode, terminalWindow = null) => {
        activeMode = mode;
        const deviceId = root.dataset.deviceId || deviceSelect?.value || '';
        const { response, payload } = await post('face_enrollment_start', {
            mode,
            device_id: deviceId,
        });
        if (!response.ok || !payload.success) throw new Error(friendlyMessage(payload.message, 'Không thể bắt đầu đăng ký. Vui lòng thử lại.'));
        enrollmentSessionOpen = true;
        terminalLink.href = `/?action=man-hinh-cham-cong&device_id=${encodeURIComponent(deviceId)}`;
        terminalLink.hidden = false;
        if (terminalWindow && !terminalWindow.closed) {
            terminalWindow.location = terminalLink.href;
        }
        captured = 0;
        duplicateCheckStatus = null;
        if (cameraWrap) cameraWrap.hidden = false;
        renderStep();
        guide.dataset.state = 'adjust';
        if (!root.open) root.showModal();
        result.hidden = true;
        setCamera(true);
        cancelButton.hidden = false;
        captureButton.hidden = true;
        manualFallbackButton.hidden = true;
        completeButton.hidden = true;
        completeButton.disabled = true;
        feedback.textContent = mode === 'AUTO'
            ? 'Phiên đăng ký sẽ mở ở màn hình camera. Hệ thống tự chụp lần lượt 5 hướng.'
            : 'Làm theo hướng dẫn cho từng góc. Khi ảnh đạt yêu cầu, chọn “Chụp hướng hiện tại”.';
        startPosePolling(mode);
    };

    startButton.addEventListener('click', async () => {
        if (sampleCount > 0 && !window.confirm('Mẫu khuôn mặt cũ sẽ được giữ nguyên cho đến khi đủ 5 mẫu mới và lưu thành công. Bắt đầu đăng ký lại?')) {
            return;
        }
        startButton.disabled = true;
        startRequestPending = true;
        if (dialogCloseButton) dialogCloseButton.disabled = true;
        const selectedMode = modeSelect?.value || 'AUTO';
        if (!root.open) root.showModal();
        const terminalWindow = window.open('about:blank', `attendance-terminal-${root.dataset.deviceId || 'device'}`);
        try {
            showResult('Đang kết nối camera. Lần mở đầu có thể mất vài giây.', 'info');
            await beginEnrollment(selectedMode, terminalWindow);
        } catch (error) {
            if (terminalWindow && !terminalWindow.closed) terminalWindow.close();
            if (root.open) root.close();
            setCamera(false);
            showResult(friendlyMessage(error.message, 'Không thể bắt đầu đăng ký. Vui lòng thử lại hoặc báo quản lý.'), 'error');
        } finally {
            startRequestPending = false;
            if (dialogCloseButton) dialogCloseButton.disabled = false;
            startButton.disabled = false;
        }
    });

    captureButton.addEventListener('click', async () => {
        if (activeMode !== 'MANUAL' || busy || !running) return;
        captureButton.disabled = true;
        try {
            const { response, payload } = await post('face_enrollment_capture');
            if (!response.ok || !payload.success) throw new Error(friendlyMessage(payload.reason || payload.message, 'Không thể chụp hướng này. Vui lòng thử lại.'));
            const previous = captured;
            captured = Number(payload.captured ?? captured);
            renderStep();
            showCapturedThumbnails(previous, captured, Boolean(payload.complete));
            captureButton.hidden = true;
            if (payload.complete || captured >= poses.length) {
                stopPosePolling();
                showCompletedReview(payload.duplicate_check, payload.demo_duplicate_bypass_enabled);
            } else {
                feedback.textContent = `Đã ghi nhận ${captured}/5 ảnh · Hướng tiếp theo: ${poses[captured].label}`;
            }
        } catch (error) {
            feedback.textContent = friendlyMessage(error.message, 'Không thể chụp hướng này. Vui lòng thử lại.');
        } finally {
            captureButton.disabled = false;
        }
    });

    manualFallbackButton.addEventListener('click', async () => {
        manualFallbackButton.disabled = true;
        try {
            await cancelOpenEnrollmentSession();
            modeSelect.value = 'MANUAL';
            await beginEnrollment('MANUAL');
        } catch (error) {
            showResult(friendlyMessage(error.message, 'Không thể tiếp tục đăng ký. Vui lòng thử lại hoặc báo quản lý.'), 'error');
        } finally {
            manualFallbackButton.disabled = false;
        }
    });

    completeButton.addEventListener('click', async () => {
        if (completeBusy || completeButton.disabled || completeButton.hidden) return;
        completeBusy = true;
        const confirmDemoUnverified = demoDuplicateBypassAvailable;
        if (confirmDemoUnverified && !window.confirm(
            'Chế độ thử nghiệm: hiện chưa thể kiểm tra khuôn mặt trùng. Bạn có xác nhận tiếp tục lưu 5 ảnh khuôn mặt cho nhân viên này không?'
        )) {
            completeBusy = false;
            return;
        }
        completeButton.disabled = true;
        try {
            const { response, payload } = await post('face_enrollment_complete', confirmDemoUnverified
                ? { confirm_demo_unverified: '1' }
                : {});
            if (!response.ok || !payload.success) {
                if (payload.duplicate_check) {
                    renderDuplicateCheck(
                        payload.duplicate_check, payload.demo_duplicate_bypass_enabled
                    );
                }
                const error = new Error(friendlyMessage(payload.message, 'Không thể lưu 5 ảnh khuôn mặt. Các ảnh đã chụp vẫn được giữ để thử lại.'));
                error.duplicateCheck = payload.duplicate_check;
                error.demoDuplicateBypassEnabled = payload.demo_duplicate_bypass_enabled;
                throw error;
            }
            enrollmentSessionOpen = false;
            showResult(payload.demo_duplicate_check_skipped
                ? friendlyMessage(payload.message, 'Ảnh đã lưu, nhưng dịch vụ nhận diện chưa sẵn sàng. Hãy liên hệ quản trị viên.')
                : (payload.gallery_updated
                ? 'Đã đăng ký 5 ảnh khuôn mặt.'
                : 'Đã lưu 5 ảnh khuôn mặt, nhưng dịch vụ nhận diện chưa cập nhật. Nhận diện đang tạm dừng; hãy liên hệ quản trị viên.'),
                payload.demo_duplicate_check_skipped || !payload.gallery_updated ? 'warning' : 'success');
            stopPosePolling();
            setCamera(false);
            if (root.open) root.close();
            setTimeout(() => window.location.reload(), 900);
        } catch (error) {
            if (error.duplicateCheck) {
                renderDuplicateCheck(error.duplicateCheck, error.demoDuplicateBypassEnabled);
            } else {
                completeButton.disabled = !canSaveCurrentBatch();
            }
            showResult(friendlyMessage(error.message, 'Không thể lưu ảnh khuôn mặt. Các ảnh đã chụp vẫn được giữ để thử lại.'), 'error');
        } finally {
            completeBusy = false;
        }
    });

    if (dialogCloseButton) {
        dialogCloseButton.addEventListener('click', () => cancelButton.click());
    }
    root.addEventListener('cancel', (event) => {
        event.preventDefault();
        if (enrollmentSessionOpen) {
            cancelButton.click();
        } else if (startRequestPending) {
            return;
        } else {
            stopPosePolling();
            setCamera(false);
            root.close();
        }
    });
    root.addEventListener('close', () => {
        stopPosePolling();
        setCamera(false);
    });

    cancelButton.addEventListener('click', async () => {
        stopPosePolling();
        try {
            await cancelOpenEnrollmentSession({ discardCompleted: true });
        } catch (error) {
            showResult(`${friendlyMessage(error.message, 'Không thể hủy phiên đăng ký.')} Hãy thử lại.`, 'error');
            return;
        }
        setCamera(false);
        if (root.open) root.close();
        guide.dataset.state = 'adjust';
        thumbnails.forEach((figure) => figure.querySelector('img')?.removeAttribute('src'));
        thumbnails.forEach((figure) => figure.classList.remove('is-complete'));
        showResult('Đã hủy phiên. Chưa có mẫu nào được lưu.', 'info');
    });

    if (deleteButton) {
        deleteButton.addEventListener('click', async () => {
            if (!window.confirm('Xóa toàn bộ mẫu khuôn mặt của nhân viên này? Hồ sơ, tài khoản và lịch sử chấm công sẽ được giữ nguyên.')) return;
            deleteButton.disabled = true;
            try {
                const { response, payload } = await post('face_registration_delete');
                if (!response.ok || !payload.success) throw new Error(friendlyMessage(payload.message, 'Không thể xóa đăng ký khuôn mặt. Vui lòng thử lại.'));
                showResult('Đã xóa toàn bộ mẫu khuôn mặt.', 'success');
                setTimeout(() => window.location.reload(), 700);
            } catch (error) {
                deleteButton.disabled = false;
            showResult(friendlyMessage(error.message, 'Không thể xóa đăng ký khuôn mặt. Vui lòng thử lại.'), 'error');
            }
        });
    }

    const dialog = document.querySelector('[data-face-lightbox]');
    const dialogImage = dialog.querySelector('[data-face-lightbox-image]');
    const dialogTitle = dialog.querySelector('[data-face-lightbox-title]');
    section.querySelectorAll('[data-face-preview]').forEach((button) => {
        button.addEventListener('click', () => {
            dialogImage.src = button.dataset.facePreview;
            dialogTitle.textContent = button.getAttribute('aria-label') || 'Ảnh mẫu khuôn mặt';
            dialog.showModal();
        });
    });
    dialog.querySelector('[data-face-lightbox-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('close', () => {
        dialogImage.removeAttribute('src');
    });

    const restorePendingEnrollment = async () => {
        try {
            const { response, payload } = await post('face_enrollment_pose');
            if (!response.ok || !payload.success) return;
            const mode = payload.mode === 'AUTO' ? 'AUTO' : 'MANUAL';
            const restoredCount = Math.max(0, Math.min(poses.length, Number(payload.captured || 0)));
            if (payload.state === 'IDLE' || (restoredCount === 0 && payload.state !== 'ENROLLING')) return;

            activeMode = mode;
            captured = restoredCount;
            enrollmentSessionOpen = true;
            if (!root.open) root.showModal();
            result.hidden = true;
            if (cameraWrap) cameraWrap.hidden = false;
            cancelButton.hidden = false;
            captureButton.hidden = true;
            manualFallbackButton.hidden = true;
            terminalLink.href = `/?action=man-hinh-cham-cong&device_id=${encodeURIComponent(root.dataset.deviceId || deviceSelect?.value || '')}`;
            terminalLink.hidden = false;
            renderStep();
            showCapturedThumbnails(0, captured, true);

            if (payload.complete || payload.state === 'AWAITING_CONFIRMATION' || captured >= poses.length) {
                stopPosePolling();
                guide.dataset.state = 'ready';
                showCompletedReview(payload.duplicate_check, payload.demo_duplicate_bypass_enabled);
                return;
            }

            guide.dataset.state = 'adjust';
            feedback.textContent = `Đã khôi phục phiên đăng ký · ${captured}/5 ảnh. Có thể tiếp tục mà không mất ảnh đã chụp.`;
            setCamera(true);
            startPosePolling(mode);
        } catch (error) {
            showResult(friendlyMessage(error.message, 'Không thể khôi phục phiên đăng ký. Vui lòng bắt đầu lại.'), 'error');
        }
    };
    void restorePendingEnrollment();
})();

