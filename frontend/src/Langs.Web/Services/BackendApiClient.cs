using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Langs.Web.Models;

namespace Langs.Web.Services;

public sealed class BackendApiClient(HttpClient httpClient)
{
    public async Task<(AuthResponseDto? Data, string? Error)> LoginAsync(string email, string password, CancellationToken ct = default)
    {
        var resp = await httpClient.PostAsJsonAsync("/api/v1/auth/login", new { email, password }, ct);
        if (!resp.IsSuccessStatusCode)
        {
            return (null, await ExtractErrorAsync(resp, "Invalid email or password.", ct));
        }
        var data = await resp.Content.ReadFromJsonAsync<AuthResponseDto>(cancellationToken: ct);
        return (data, null);
    }

    public async Task<(AuthResponseDto? Data, string? Error)> RegisterAsync(
        string email,
        string password,
        string displayName,
        string cefrLevel,
        CancellationToken ct = default)
    {
        var resp = await httpClient.PostAsJsonAsync("/api/v1/auth/register", new
        {
            email,
            password,
            display_name = displayName,
            cefr_level = cefrLevel,
        }, ct);
        if (!resp.IsSuccessStatusCode)
        {
            return (null, await ExtractErrorAsync(resp, "Registration failed.", ct));
        }
        var data = await resp.Content.ReadFromJsonAsync<AuthResponseDto>(cancellationToken: ct);
        return (data, null);
    }

    public async Task LogoutAsync(string accessToken, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(accessToken))
        {
            return;
        }
        using var req = new HttpRequestMessage(HttpMethod.Post, "/api/v1/auth/logout");
        req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        try
        {
            await httpClient.SendAsync(req, ct);
        }
        catch
        {
            // Ignore transient logout network errors; local auth cookie is still cleared
        }
    }

    public async Task<ConversationDto?> GetOrCreateLatestConversationAsync(string accessToken, CancellationToken ct = default)
    {
        var list = await ListConversationsAsync(accessToken, ct);
        if (list.Count > 0)
        {
            return list[0];
        }
        return await CreateConversationAsync(accessToken, "English Practice", ct);
    }

    public async Task<List<ConversationDto>> ListConversationsAsync(string accessToken, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(HttpMethod.Get, "/api/v1/conversations");
        req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        var resp = await httpClient.SendAsync(req, ct);
        if (!resp.IsSuccessStatusCode)
        {
            return [];
        }
        return await resp.Content.ReadFromJsonAsync<List<ConversationDto>>(cancellationToken: ct) ?? [];
    }

    public async Task<ConversationDto?> CreateConversationAsync(string accessToken, string title, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(HttpMethod.Post, "/api/v1/conversations")
        {
            Content = JsonContent.Create(new { title }),
        };
        req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        var resp = await httpClient.SendAsync(req, ct);
        if (!resp.IsSuccessStatusCode)
        {
            return null;
        }
        return await resp.Content.ReadFromJsonAsync<ConversationDto>(cancellationToken: ct);
    }

    public async Task<List<MessageHistoryDto>> GetMessagesAsync(string accessToken, string conversationId, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(HttpMethod.Get, $"/api/v1/conversations/{Uri.EscapeDataString(conversationId)}/messages");
        req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        var resp = await httpClient.SendAsync(req, ct);
        if (!resp.IsSuccessStatusCode)
        {
            return [];
        }
        return await resp.Content.ReadFromJsonAsync<List<MessageHistoryDto>>(cancellationToken: ct) ?? [];
    }

    public async Task<byte[]?> GetMediaBytesAsync(string audioKey, CancellationToken ct = default)
    {
        var resp = await httpClient.GetAsync($"/api/v1/media/{Uri.EscapeDataString(audioKey)}", ct);
        if (!resp.IsSuccessStatusCode)
        {
            return null;
        }
        return await resp.Content.ReadAsByteArrayAsync(ct);
    }

    private static async Task<string> ExtractErrorAsync(HttpResponseMessage resp, string fallback, CancellationToken ct)
    {
        try
        {
            var json = await resp.Content.ReadAsStringAsync(ct);
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.TryGetProperty("detail", out var detailProp))
            {
                return detailProp.GetString() ?? fallback;
            }
        }
        catch
        {
            // Ignore malformed error body
        }
        return fallback;
    }
}
