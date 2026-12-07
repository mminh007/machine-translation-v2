window.langsChat = {
    currentAudio: null,
    scrollToBottom: function (el) {
        if (!el) return;
        el.scrollTop = el.scrollHeight;
    },
    playAudio: function (url) {
        if (!url) return;
        if (this.currentAudio) {
            this.currentAudio.pause();
            this.currentAudio = null;
        }
        const audio = new Audio(url);
        this.currentAudio = audio;
        audio.play().catch(function () { });
    }
};
