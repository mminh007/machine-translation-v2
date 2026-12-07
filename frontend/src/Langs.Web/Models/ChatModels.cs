using System.Text.Json.Serialization;

namespace Langs.Web.Models;

public sealed record UserProfileDto(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("email")] string Email,
    [property: JsonPropertyName("display_name")] string DisplayName,
    [property: JsonPropertyName("cefr_level")] string CefrLevel);

public sealed record AuthResponseDto(
    [property: JsonPropertyName("access_token")] string AccessToken,
    [property: JsonPropertyName("token_type")] string TokenType,
    [property: JsonPropertyName("user")] UserProfileDto User);

public sealed record ConversationDto(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("title")] string Title,
    [property: JsonPropertyName("created_at")] DateTimeOffset CreatedAt,
    [property: JsonPropertyName("updated_at")] DateTimeOffset UpdatedAt);

public sealed record CorrectionCardDto(
    [property: JsonPropertyName("original_text")] string OriginalText,
    [property: JsonPropertyName("natural_text")] string NaturalText,
    [property: JsonPropertyName("explanation_vi")] string ExplanationVi);

public sealed record PronunciationWordDto(
    [property: JsonPropertyName("word")] string Word,
    [property: JsonPropertyName("score")] int Score,
    [property: JsonPropertyName("level")] string Level,
    [property: JsonPropertyName("ipa")] string Ipa);

public sealed record PedagogyDataDto(
    [property: JsonPropertyName("vietnamese_hint")] string? VietnameseHint,
    [property: JsonPropertyName("has_mistake")] bool HasMistake,
    [property: JsonPropertyName("correction_card")] CorrectionCardDto? CorrectionCard,
    [property: JsonPropertyName("pronunciation_words")] List<PronunciationWordDto>? PronunciationWords,
    [property: JsonPropertyName("suggested_replies")] List<string>? SuggestedReplies);

public sealed record MessageHistoryDto(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("conversation_id")] string ConversationId,
    [property: JsonPropertyName("role")] string Role,
    [property: JsonPropertyName("input_mode")] string InputMode,
    [property: JsonPropertyName("content_text")] string ContentText,
    [property: JsonPropertyName("tts_audio_key")] string? TtsAudioKey,
    [property: JsonPropertyName("tts_audio_url")] string? TtsAudioUrl,
    [property: JsonPropertyName("pedagogy_data")] PedagogyDataDto? PedagogyData,
    [property: JsonPropertyName("is_blocked")] bool IsBlocked,
    [property: JsonPropertyName("block_reason")] string? BlockReason,
    [property: JsonPropertyName("ttft_ms")] int? TtftMs,
    [property: JsonPropertyName("created_at")] DateTimeOffset CreatedAt);

public sealed record CorrectionCardModel(
    string OriginalText,
    string NaturalText,
    string ExplanationVi);

public sealed record PronunciationWordModel(
    string Word,
    int Score,
    string Level,
    string Ipa)
{
    public string GetBadgeCssClass()
    {
        var normalized = Level.Trim().ToLowerInvariant();
        if (normalized == "green" || (string.IsNullOrEmpty(normalized) && Score >= 80))
        {
            return "bg-success-subtle text-success-emphasis border border-success-subtle";
        }
        if (normalized == "yellow" || (string.IsNullOrEmpty(normalized) && Score >= 50))
        {
            return "bg-warning-subtle text-warning-emphasis border border-warning-subtle";
        }
        return "bg-danger-subtle text-danger-emphasis border border-danger-subtle";
    }
}

public sealed class ChatMessageViewModel
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Role { get; set; } = "assistant";
    public string ContentText { get; set; } = string.Empty;
    public bool IsStreaming { get; set; }
    public string? StatusLabel { get; set; }
    public string? TtsAudioKey { get; set; }
    public string? VietnameseHint { get; set; }
    public bool IsVietnameseHintVisible { get; set; } // Hidden by default to train English reflex
    public bool HasMistake { get; set; }
    public CorrectionCardModel? CorrectionCard { get; set; }
    public List<PronunciationWordModel> PronunciationWords { get; set; } = [];
    public List<string> SuggestedReplies { get; set; } = [];
    public bool IsBlocked { get; set; }
    public string? BlockCategory { get; set; }
}
