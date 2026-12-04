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
    const stepLabel = root.querySelector('[data-face-step]');
    const feedback = root.querySelector('[data-face-feedback]');
    const poseList = root.querySelector('[data-face-pose-list]');
    const guide = root.querySelector('[data-face-guide]');
    const setGuideState = (state) => {
        if (guide) guide.dataset.state = state;
    };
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
    let activeMode = 'AUTO';
    let duplicateCheckStatus = null;
    let duplicateCheckResult = null;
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
        THRESHOLD_NOT_CALIBRATED: 'chưa có ngưỡng chống trùng được hiệu chuẩn cho model Fine-tuned.',
        THRESHOLD_MISSING: 'chưa có ngưỡng chống trùng được hiệu chuẩn cho model Fine-tuned.',
        THRESHOLD_INVALID: 'ngưỡng chống trùng không hợp lệ.',
        THRESHOLD_NOT_VALIDATED: 'ngưỡng chống trùng chưa được xác nhận.',
        MODEL_MISMATCH: 'cấu hình chống trùng chưa khớp model Fine-tuned.',
        AGGREGATION_MISMATCH: 'cấu hình so sánh mẫu chống trùng không khớp.',
        CALIBRATION_REPORT_MISSING: 'chưa có báo cáo hiệu chuẩn chống trùng cho model Fine-tuned.',
        CALIBRATION_REPORT_INVALID: 'báo cáo hiệu chuẩn chống trùng không hợp lệ.',
        CALIBRATION_CONFIG_MISMATCH: 'cấu hình hiệu chuẩn chống trùng không khớp.',
        CALIBRATION_TARGETS_NOT_MET: 'hiệu chuẩn chống trùng chưa đạt mục tiêu an toàn.',
        CALIBRATION_DATA_INSUFFICIENT: 'chưa đủ dữ liệu để hiệu chuẩn chống trùng.',
        INCOMPLETE_GALLERY: 'gallery có nhân viên chưa đủ 5 mẫu để đối chiếu.',
        GALLERY_UNAVAILABLE: 'gallery Fine-tuned hiện chưa thể đối chiếu.',
        GALLERY_ENROLLMENT_LOCK_UNAVAILABLE: 'không thể khóa gallery trong lúc kiểm tra trùng.',
        INVALID_OR_UNREADABLE_EMBEDDING: 'có embedding không hợp lệ hoặc không đọc được.',
        INVALID_GALLERY_DIMENSION: 'gallery có vector không đúng 512 chiều.',
        INVALID_GALLERY_IDENTITY: 'gallery có mã nhân viên không hợp lệ.',
    }[reason] || '');

    const canSaveCurrentBatch = () => captured === poses.length && (
        duplicateCheckStatus === 'CLEAR'
        || duplicateCheckStatus === 'REVIEW_REQUIRED'
        || duplicateCheckStatus === 'CHECK_UNAVAILABLE'
    );
    const renderDuplicateCheck = (check, demoBypassEnabled = false) => {
        duplicateCheckResult = check || null;
        duplicateCheckStatus = check?.status || 'CHECK_UNAVAILABLE';
        const demoReasonAllowed = check?.reason === 'THRESHOLD_NOT_CALIBRATED';
        demoDuplicateBypassAvailable = Boolean(
            demoBypassEnabled && duplicateCheckStatus === 'CHECK_UNAVAILABLE' && demoReasonAllowed
        );
        completeButton.disabled = !canSaveCurrentBatch();

        if (duplicateCheckStatus === 'CLEAR') {
            setGuideState('ready');
            feedback.textContent = 'Không phát hiện khuôn mặt trùng theo ngưỡng đã hiệu chuẩn. Có thể lưu 5 ảnh.';
            completeButton.textContent = 'Lưu 5 mẫu';
            completeButton.title = feedback.textContent;
            return;
        }

        if (duplicateCheckStatus === 'REVIEW_REQUIRED') {
            const candidateId = Number(check.candidate_id);
            const employeeCode = Number.isInteger(candidateId) && candidateId > 0
                ? 'NV' + String(candidateId).padStart(3, '0')
                : 'nhân viên khác';
            const candidateName = check.candidate_name ? ' · ' + check.candidate_name : '';
            const similarity = Number(check.similarity);
            const score = Number.isFinite(similarity) ? similarity.toFixed(4) : 'không có';
            setGuideState('warning');
            feedback.textContent = 'AI đã so sánh 5 mẫu với gallery Fine-tuned. Mẫu gần nhất: '
                + employeeCode + candidateName + '; cosine ' + score
                + ' (không phải xác suất). Chưa có ngưỡng chuẩn nên AI không kết luận trùng hay không. '
                + 'Admin hãy kiểm tra hồ sơ nhân viên đối chiếu trước khi xác nhận lưu.';
            completeButton.textContent = 'Kiểm tra & lưu 5 mẫu';
            completeButton.title = feedback.textContent;
            return;
        }

        if (duplicateCheckStatus === 'SUSPECTED_DUPLICATE') {
            const candidateId = Number(check.candidate_id);
            const employeeCode = Number.isInteger(candidateId) && candidateId > 0
                ? 'NV' + String(candidateId).padStart(3, '0')
                : 'nhân viên khác';
            const candidateName = check.candidate_name ? ' · ' + check.candidate_name : '';
            const similarity = Number(check.similarity);
            const score = Number.isFinite(similarity) ? similarity.toFixed(4) : 'không có';
            setGuideState('fail');
            feedback.textContent = check.code === 'OBSERVED_DUPLICATE_HARD_BLOCK'
                ? 'Khuôn mặt nghi trùng với ' + employeeCode + candidateName + '; cosine ' + score
                    + '. Điểm này chạm mốc chặn trùng đã ghi nhận. Không thể xác nhận để lưu sang nhân viên khác.'
                : 'Ngưỡng chống trùng đã hiệu chuẩn cho thấy khả năng trùng với '
                    + employeeCode + candidateName + '; cosine ' + score + '. Không thể lưu mẫu trùng.';
            completeButton.textContent = 'Đã chặn đăng ký trùng';
            completeButton.title = feedback.textContent;
            return;
        }
        if (demoDuplicateBypassAvailable) {
            setGuideState('warning');
            feedback.textContent = 'Chế độ thử nghiệm: chưa thể kiểm tra khuôn mặt trùng. Cần xác nhận trước khi tiếp tục lưu.';
            completeButton.title = feedback.textContent;
            return;
        }

        const detail = duplicateUnavailableReason(check?.reason);
        setGuideState('fail');
        feedback.textContent = `${detail || 'Chưa thể kiểm tra khuôn mặt trùng an toàn.'} Năm ảnh vẫn được giữ. Bấm thử lại để chạy lại kiểm tra; hệ thống vẫn không lưu nếu AI hoặc gallery chưa kiểm tra được.`;
        completeButton.textContent = 'Thử kiểm tra lại';
        completeButton.title = feedback.textContent;
    };

    const showCompletedReview = (duplicateCheck, demoBypassEnabled = false) => {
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
            ? `Tiến độ thu mẫu ${captured + 1}/5`
            : 'Đã hoàn tất 5/5 mẫu';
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

    const inspectPose = async () => {
        if (!running || busy) return;
        busy = true;
        try {
            const { response, payload } = await post('face_enrollment_pose');
            if (!response.ok || !payload.success) {
                setGuideState('fail');
                const stable = Number(payload.stable_frame_count || 0);
                const required = Number(payload.stable_frames_required || (activeMode === 'AUTO' ? 5 : 8));
                feedback.textContent = `Kiosk đang kiểm tra ảnh · đã thu ${captured}/5 mẫu. ${friendlyMessage(payload.reason || payload.message, 'Chưa nhận được trạng thái mới từ Kiosk.')}`;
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
                setGuideState('fail');
                captureButton.hidden = true;
                manualFallbackButton.hidden = false;
                completeButton.hidden = true;
                feedback.textContent = 'Tự động đã tạm dừng. Hướng dẫn và khung hình đang ở Kiosk; Admin có thể tiếp tục bằng cách chụp thủ công.';
                return;
            }

            if (payload.complete || payload.state === 'AWAITING_CONFIRMATION' || captured >= poses.length) {
                // AUTO samples are copied from the AI worker into the PHP session
                // only after all five have passed validation. Reload every indexed
                // image now that hydrateAutoSamples() has completed.
                showCapturedThumbnails(captured, captured, true);
                stopPosePolling();
                setGuideState('ready');
                showCompletedReview(payload.duplicate_check, payload.demo_duplicate_bypass_enabled);
                return;
            }

            if (payload.auto_captured) {
                setGuideState('ready');
                feedback.textContent = `Đã thu ${captured}/5 mẫu. Hướng dẫn bước tiếp theo đang hiển thị trên Kiosk.`;
                return;
            }

            const stable = Number(payload.stable_frame_count || 0);
            const required = Number(payload.stable_frames_required || (activeMode === 'AUTO' ? 5 : 8));
            const expected = poses[captured]?.label || 'Hoàn tất 5 góc';
            setGuideState(payload.ready ? 'ready' : 'adjust');
            if (activeMode === 'MANUAL') {
                captureButton.hidden = !(payload.ready && stable >= required);
                feedback.textContent = `${payload.ready ? 'Kiosk báo ảnh đạt yêu cầu' : 'Đang kiểm tra trên Kiosk'} · ${captured}/5 mẫu · dùng nút chụp khi sẵn sàng.`;
            } else {
                captureButton.hidden = true;
                feedback.textContent = `${expected} · đang thu mẫu tự động · ${captured}/5. Hướng dẫn trực tiếp nằm trên Kiosk.`;
            }
        } catch (error) {
            setGuideState('fail');
            feedback.textContent = `Kiosk chưa sẵn sàng · ${friendlyMessage(error.message, 'Vui lòng kiểm tra kết nối Kiosk.')}`;
        } finally {
            busy = false;
        }
    };

    const startPosePolling = (mode) => {
        stopPosePolling();
        activeMode = mode;
        running = true;
        poseTimer = window.setInterval(() => { void inspectPose(); }, mode === 'AUTO' ? 900 : 150);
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
        renderStep();
        setGuideState('adjust');
        if (!root.open) root.showModal();
        result.hidden = true;
        cancelButton.hidden = false;
        captureButton.hidden = true;
        manualFallbackButton.hidden = true;
        completeButton.hidden = true;
        completeButton.disabled = true;
        feedback.textContent = mode === 'AUTO'
            ? 'Đang thu mẫu theo hướng dẫn trên Kiosk. Admin có thể theo dõi tiến độ và ảnh tạm tại đây.'
            : 'Hướng dẫn góc hiển thị trên Kiosk. Admin bấm chụp khi Kiosk báo đúng góc.';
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
            showResult('Đang mở Kiosk để kết nối camera. Lần mở đầu có thể mất vài giây.', 'info');
            await beginEnrollment(selectedMode, terminalWindow);
        } catch (error) {
            const message = friendlyMessage(error.message, 'Không thể bắt đầu đăng ký. Vui lòng thử lại hoặc báo quản lý.');
            if (enrollmentSessionOpen) {
                // If the server accepted the start request, keep that session and
                // recover the monitor instead of closing the Kiosk and orphaning it.
                if (!root.open) root.showModal();
                if (terminalWindow && !terminalWindow.closed && terminalLink.href) {
                    terminalWindow.location = terminalLink.href;
                }
                startPosePolling(selectedMode);
                showResult(`Phiên đăng ký đã bắt đầu; đang khôi phục theo dõi. ${message}`, 'warning');
            } else {
                if (terminalWindow && !terminalWindow.closed) terminalWindow.close();
                if (root.open) root.close();
                showResult(message, 'error');
            }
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
                feedback.textContent = `Đã ghi nhận ${captured}/5 ảnh. Hướng dẫn bước tiếp theo đang hiển thị trên Kiosk.`;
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
            const reviewRequired = error.duplicateCheck?.status === 'REVIEW_REQUIRED';
            showResult(
                friendlyMessage(error.message, 'Không thể lưu ảnh khuôn mặt. Các ảnh đã chụp vẫn được giữ để thử lại.'),
                reviewRequired ? 'warning' : 'error'
            );
        } finally {
            manualFallbackButton.disabled = false;
        }
    });

    completeButton.addEventListener('click', async () => {
        if (completeBusy || completeButton.disabled || completeButton.hidden) return;
        completeBusy = true;
        const confirmDemoUnverified = demoDuplicateBypassAvailable;
        const confirmDuplicateReview = duplicateCheckStatus === 'REVIEW_REQUIRED';
        if (confirmDuplicateReview) {
            const check = duplicateCheckResult || {};
            const candidateId = Number(check.candidate_id);
            const candidateCode = Number.isInteger(candidateId) && candidateId > 0
                ? 'NV' + String(candidateId).padStart(3, '0')
                : 'nhân viên khác';
            const score = Number.isFinite(Number(check.similarity))
                ? Number(check.similarity).toFixed(4)
                : 'không có';
            const confirmMessage = 'AI đã so sánh với gallery nhưng chưa có ngưỡng chống trùng chuẩn. Mẫu gần nhất là '
                + candidateCode + (check.candidate_name ? ' · ' + check.candidate_name : '')
                + ', cosine ' + score + '. Hãy kiểm tra hồ sơ nhân viên này. Chỉ xác nhận nếu bạn đã kiểm tra hồ sơ và chắc chắn người đăng ký khác người trong hồ sơ đối chiếu. Nếu là cùng người hoặc còn nghi ngờ, hãy hủy. Bạn có xác nhận lưu không?';
            if (!window.confirm(confirmMessage)) {
                completeBusy = false;
                return;
            }
        }
        if (confirmDemoUnverified && !window.confirm(
            'Chế độ thử nghiệm: hiện chưa thể kiểm tra khuôn mặt trùng. Bạn có xác nhận tiếp tục lưu 5 ảnh khuôn mặt cho nhân viên này không?'
        )) {
            completeBusy = false;
            return;
        }
        completeButton.disabled = true;
        try {
            const values = {};
            if (confirmDemoUnverified) values.confirm_demo_unverified = '1';
            if (confirmDuplicateReview) values.confirm_duplicate_review = '1';
            const { response, payload } = await post('face_enrollment_complete', values);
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
                ? (payload.manual_duplicate_review_confirmed
                    ? 'Đã lưu 5 ảnh sau khi Admin xác nhận kết quả so sánh.'
                    : 'Đã đăng ký 5 ảnh khuôn mặt.')
                : 'Đã lưu 5 ảnh khuôn mặt, nhưng dịch vụ nhận diện chưa cập nhật. Nhận diện đang tạm dừng; hãy liên hệ quản trị viên.'),
                payload.demo_duplicate_check_skipped || !payload.gallery_updated ? 'warning' : 'success');
            stopPosePolling();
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
            root.close();
        }
    });
    root.addEventListener('close', () => {
        stopPosePolling();
    });

    cancelButton.addEventListener('click', async () => {
        stopPosePolling();
        try {
            await cancelOpenEnrollmentSession({ discardCompleted: true });
        } catch (error) {
            showResult(`${friendlyMessage(error.message, 'Không thể hủy phiên đăng ký.')} Hãy thử lại.`, 'error');
            return;
        }
        if (root.open) root.close();
        setGuideState('adjust');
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
                cancelButton.hidden = false;
            captureButton.hidden = true;
            manualFallbackButton.hidden = true;
            terminalLink.href = `/?action=man-hinh-cham-cong&device_id=${encodeURIComponent(root.dataset.deviceId || deviceSelect?.value || '')}`;
            terminalLink.hidden = false;
            renderStep();
            showCapturedThumbnails(0, captured, true);

            if (payload.complete || payload.state === 'AWAITING_CONFIRMATION' || captured >= poses.length) {
                stopPosePolling();
                setGuideState('ready');
                showCompletedReview(payload.duplicate_check, payload.demo_duplicate_bypass_enabled);
                return;
            }

            setGuideState('adjust');
            feedback.textContent = `Đã khôi phục phiên · ${captured}/5 ảnh. Hướng dẫn trực tiếp đang hiển thị trên Kiosk.`;
                startPosePolling(mode);
        } catch (error) {
            showResult(friendlyMessage(error.message, 'Không thể khôi phục phiên đăng ký. Vui lòng bắt đầu lại.'), 'error');
        }
    };
    void restorePendingEnrollment();
})();
