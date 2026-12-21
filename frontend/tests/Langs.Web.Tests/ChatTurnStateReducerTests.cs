using Langs.Web.Grpc;
using Langs.Web.Models;
using Langs.Web.Services;

namespace Langs.Web.Tests;

public class ChatTurnStateReducerTests
{
    [Fact]
    public void StatusTransitions_UpdateLabelAndClearOnFinalChunk()
    {
        var vm = new ChatMessageViewModel();

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            Status = new StatusUpdate { State = AgentProcessState.Reading, Label = "Reading..." }
        });
        Assert.True(vm.IsStreaming);
        Assert.Equal("Reading...", vm.StatusLabel);

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            Status = new StatusUpdate { State = AgentProcessState.Thinking, Label = "Thinking..." }
        });
        Assert.Equal("Thinking...", vm.StatusLabel);

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            BubbleChunk = new MainBubbleChunk { MessageId = "m-1", DeltaText = "Hello ", IsFinal = false }
        });
        Assert.Null(vm.StatusLabel);
        Assert.Equal("Hello ", vm.ContentText);

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            BubbleChunk = new MainBubbleChunk { MessageId = "m-1", DeltaText = "there!", IsFinal = true }
        });
        Assert.False(vm.IsStreaming);
        Assert.Equal("Hello there!", vm.ContentText);
        Assert.Equal("m-1", vm.Id);
    }

    [Fact]
    public void TtsAndPedagogy_PopulateCardsWithHiddenVietnameseHintByDefault()
    {
        var vm = new ChatMessageViewModel();

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            TtsReady = new TtsAudioReady { MessageId = "m-2", AudioKey = "m-2.wav", AudioUrl = "/api/v1/media/m-2.wav" }
        });
        Assert.Equal("m-2.wav", vm.TtsAudioKey);

        var pedagogy = new PedagogyMetadata
        {
            MessageId = "m-2",
            VietnameseHint = "Chào buổi sáng!",
            HasMistake = true,
            Correction = new CorrectionCard
            {
                OriginalText = "Yesterday I go home",
                NaturalText = "Yesterday, I went home.",
                ExplanationVi = "Dùng quá khứ đơn 'went'."
            }
        };
        pedagogy.SuggestedReplies.Add("I went home early.");
        pedagogy.SuggestedReplies.Add("What did you do next?");
        pedagogy.PronunciationWords.Add(new PronunciationWord { Word = "went", Score = 92, Level = "green", Ipa = "/wɛnt/" });

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent { Pedagogy = pedagogy });

        Assert.Equal("Chào buổi sáng!", vm.VietnameseHint);
        Assert.False(vm.IsVietnameseHintVisible);
        Assert.True(vm.HasMistake);
        Assert.NotNull(vm.CorrectionCard);
        Assert.Equal("Yesterday, I went home.", vm.CorrectionCard!.NaturalText);
        Assert.Equal(2, vm.SuggestedReplies.Count);
        Assert.Single(vm.PronunciationWords);
    }

    [Fact]
    public void PronunciationWordModel_MapsGreenYellowRedBadgeClasses()
    {
        var green = new PronunciationWordModel("coffee", 90, "green", "/ˈkɔːfi/");
        var yellow = new PronunciationWordModel("yesterday", 65, "yellow", "/ˈjɛstərdeɪ/");
        var red = new PronunciationWordModel("think", 35, "red", "/θɪŋk/");

        Assert.Contains("bg-success-subtle", green.GetBadgeCssClass());
        Assert.Contains("bg-warning-subtle", yellow.GetBadgeCssClass());
        Assert.Contains("bg-danger-subtle", red.GetBadgeCssClass());
        Assert.Equal("/θɪŋk/", red.Ipa);
    }

    [Fact]
    public void GuardrailBlock_SetsStandardMessageAndClearsStreaming()
    {
        var vm = new ChatMessageViewModel { IsStreaming = true, StatusLabel = "Reading..." };

        ChatTurnStateReducer.Apply(vm, new ChatStreamEvent
        {
            GuardrailBlock = new GuardrailBlock
            {
                MessageId = "m-blk",
                Category = "PROMPT_INJECTION_SYSTEM_PROBE",
                StandardMessage = "Cannot share source code."
            }
        });

        Assert.True(vm.IsBlocked);
        Assert.False(vm.IsStreaming);
        Assert.Null(vm.StatusLabel);
        Assert.Equal("PROMPT_INJECTION_SYSTEM_PROBE", vm.BlockCategory);
        Assert.Equal("Cannot share source code.", vm.ContentText);
        Assert.Empty(vm.SuggestedReplies);
        Assert.Null(vm.CorrectionCard);
    }

    [Fact]
    public void PedagogyAndPostBubbleStatus_DoNotCorruptBubbleStreamingFlag()
    {
        var streamingVm = new ChatMessageViewModel { IsStreaming = true, ContentText = "Partial " };
        ChatTurnStateReducer.Apply(streamingVm, new ChatStreamEvent
        {
            Pedagogy = new PedagogyMetadata { MessageId = "m-3", VietnameseHint = "Tạm" }
        });
        Assert.True(streamingVm.IsStreaming);

        ChatTurnStateReducer.Apply(streamingVm, new ChatStreamEvent
        {
            BubbleChunk = new MainBubbleChunk { MessageId = "m-3", DeltaText = "done.", IsFinal = true }
        });
        Assert.False(streamingVm.IsStreaming);

        ChatTurnStateReducer.Apply(streamingVm, new ChatStreamEvent
        {
            Status = new StatusUpdate { State = AgentProcessState.Analyzing, Label = "Analyzing..." }
        });
        Assert.False(streamingVm.IsStreaming);
        Assert.Equal("Analyzing...", streamingVm.StatusLabel);
    }
}
