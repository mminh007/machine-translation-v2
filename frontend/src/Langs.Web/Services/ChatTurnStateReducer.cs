using Langs.Web.Grpc;
using Langs.Web.Models;

namespace Langs.Web.Services;

public static class ChatTurnStateReducer
{
    public static void Apply(ChatMessageViewModel target, ChatStreamEvent evt)
    {
        ArgumentNullException.ThrowIfNull(target);
        ArgumentNullException.ThrowIfNull(evt);

        switch (evt.PayloadCase)
        {
            case ChatStreamEvent.PayloadOneofCase.Status:
                if (string.IsNullOrEmpty(target.ContentText))
                {
                    target.IsStreaming = true;
                }
                target.StatusLabel = string.IsNullOrWhiteSpace(evt.Status.Label)
                    ? MapStateLabel(evt.Status.State)
                    : evt.Status.Label;
                break;

            case ChatStreamEvent.PayloadOneofCase.BubbleChunk:
                if (!string.IsNullOrWhiteSpace(evt.BubbleChunk.MessageId))
                {
                    target.Id = evt.BubbleChunk.MessageId;
                }
                if (!string.IsNullOrEmpty(evt.BubbleChunk.DeltaText))
                {
                    target.StatusLabel = null;
                    target.ContentText += evt.BubbleChunk.DeltaText;
                }
                if (evt.BubbleChunk.IsFinal)
                {
                    target.StatusLabel = null;
                    target.IsStreaming = false;
                }
                break;

            case ChatStreamEvent.PayloadOneofCase.TtsReady:
                if (!string.IsNullOrWhiteSpace(evt.TtsReady.AudioKey))
                {
                    target.TtsAudioKey = evt.TtsReady.AudioKey;
                }
                break;

            case ChatStreamEvent.PayloadOneofCase.Pedagogy:
                target.StatusLabel = null;
                target.VietnameseHint = string.IsNullOrWhiteSpace(evt.Pedagogy.VietnameseHint)
                    ? null
                    : evt.Pedagogy.VietnameseHint;
                target.IsVietnameseHintVisible = false;
                target.HasMistake = evt.Pedagogy.HasMistake;
                target.CorrectionCard = evt.Pedagogy.Correction is not null && evt.Pedagogy.HasMistake
                    ? new CorrectionCardModel(
                        evt.Pedagogy.Correction.OriginalText,
                        evt.Pedagogy.Correction.NaturalText,
                        evt.Pedagogy.Correction.ExplanationVi)
                    : null;
                target.PronunciationWords = evt.Pedagogy.PronunciationWords
                    .Select(w => new PronunciationWordModel(w.Word, w.Score, w.Level, w.Ipa))
                    .ToList();
                target.SuggestedReplies = evt.Pedagogy.SuggestedReplies
                    .Where(s => !string.IsNullOrWhiteSpace(s))
                    .Take(3)
                    .ToList();
                break;

            case ChatStreamEvent.PayloadOneofCase.GuardrailBlock:
                if (!string.IsNullOrWhiteSpace(evt.GuardrailBlock.MessageId))
                {
                    target.Id = evt.GuardrailBlock.MessageId;
                }
                target.StatusLabel = null;
                target.IsStreaming = false;
                target.IsBlocked = true;
                target.BlockCategory = evt.GuardrailBlock.Category;
                target.ContentText = evt.GuardrailBlock.StandardMessage;
                target.SuggestedReplies = [];
                target.CorrectionCard = null;
                break;
        }
    }

    public static ChatMessageViewModel FromHistoryDto(MessageHistoryDto dto)
    {
        var vm = new ChatMessageViewModel
        {
            Id = dto.Id,
            Role = dto.Role,
            ContentText = dto.ContentText,
            IsStreaming = false,
            TtsAudioKey = dto.TtsAudioKey,
            IsBlocked = dto.IsBlocked,
            BlockCategory = dto.BlockReason,
            IsVietnameseHintVisible = false,
        };

        if (dto.PedagogyData is not null)
        {
            vm.VietnameseHint = string.IsNullOrWhiteSpace(dto.PedagogyData.VietnameseHint)
                ? null
                : dto.PedagogyData.VietnameseHint;
            vm.HasMistake = dto.PedagogyData.HasMistake;
            if (dto.PedagogyData.HasMistake && dto.PedagogyData.CorrectionCard is not null)
            {
                vm.CorrectionCard = new CorrectionCardModel(
                    dto.PedagogyData.CorrectionCard.OriginalText,
                    dto.PedagogyData.CorrectionCard.NaturalText,
                    dto.PedagogyData.CorrectionCard.ExplanationVi);
            }
            if (dto.PedagogyData.PronunciationWords is not null)
            {
                vm.PronunciationWords = dto.PedagogyData.PronunciationWords
                    .Select(w => new PronunciationWordModel(w.Word, w.Score, w.Level, w.Ipa))
                    .ToList();
            }
            if (dto.PedagogyData.SuggestedReplies is not null)
            {
                vm.SuggestedReplies = dto.PedagogyData.SuggestedReplies
                    .Where(s => !string.IsNullOrWhiteSpace(s))
                    .Take(3)
                    .ToList();
            }
        }

        return vm;
    }

    private static string MapStateLabel(AgentProcessState state) => state switch
    {
        AgentProcessState.Reading => "Reading...",
        AgentProcessState.Thinking => "Thinking...",
        AgentProcessState.Analyzing => "Analyzing...",
        _ => "Thinking...",
    };
}
