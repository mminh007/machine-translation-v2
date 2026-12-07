using System.Runtime.CompilerServices;
using Grpc.Core;
using Grpc.Net.Client;
using Langs.Web.Grpc;

namespace Langs.Web.Services;

public sealed class TutorGrpcClient(GrpcChannel channel)
{
    private readonly TutorChatService.TutorChatServiceClient _client = new(channel);

    public async IAsyncEnumerable<ChatStreamEvent> StreamTextChatAsync(
        string accessToken,
        string conversationId,
        string messageText,
        string targetLanguage = "en",
        [EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        var headers = new Metadata
        {
            { "authorization", $"Bearer {accessToken}" }
        };

        using var call = _client.StreamTextChat(
            new TextChatRequest
            {
                ConversationId = conversationId,
                MessageText = messageText,
                TargetLanguage = targetLanguage,
            },
            headers: headers,
            cancellationToken: cancellationToken);

        await foreach (var evt in call.ResponseStream.ReadAllAsync(cancellationToken))
        {
            yield return evt;
        }
    }
}
