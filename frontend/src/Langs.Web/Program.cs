using System.Security.Claims;
using Grpc.Net.Client;
using Langs.Web.Components;
using Langs.Web.Services;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.Authentication.Cookies;
using Microsoft.AspNetCore.DataProtection;

var builder = WebApplication.CreateBuilder(args);

var keysPath = builder.Configuration["DataProtection:KeysPath"]
    ?? Path.Combine(builder.Environment.ContentRootPath, ".local_storage", "dataprotection-keys");
Directory.CreateDirectory(keysPath);
builder.Services.AddDataProtection()
    .PersistKeysToFileSystem(new DirectoryInfo(keysPath));

builder.Services.AddRazorComponents()
    .AddInteractiveServerComponents();

builder.Services.AddAuthentication(CookieAuthenticationDefaults.AuthenticationScheme)
    .AddCookie(options =>
    {
        options.LoginPath = "/login";
        options.LogoutPath = "/auth/logout-submit";
        options.Cookie.HttpOnly = true;
        options.Cookie.SameSite = SameSiteMode.Lax;
        options.ExpireTimeSpan = TimeSpan.FromHours(24);
    });

builder.Services.AddAuthorization();
builder.Services.AddCascadingAuthenticationState();

var restBaseUrl = builder.Configuration["Backend:RestBaseUrl"] ?? "http://localhost:8000";
var grpcBaseUrl = builder.Configuration["Backend:GrpcBaseUrl"] ?? "http://localhost:50051";

builder.Services.AddHttpClient<BackendApiClient>(client =>
{
    client.BaseAddress = new Uri(restBaseUrl);
    client.Timeout = TimeSpan.FromSeconds(15);
});

builder.Services.AddSingleton(_ =>
{
    var handler = new SocketsHttpHandler
    {
        EnableMultipleHttp2Connections = true,
        PooledConnectionIdleTimeout = Timeout.InfiniteTimeSpan,
        KeepAlivePingDelay = TimeSpan.FromSeconds(30),
        KeepAlivePingTimeout = TimeSpan.FromSeconds(15),
    };
    return GrpcChannel.ForAddress(grpcBaseUrl, new GrpcChannelOptions { HttpHandler = handler });
});

builder.Services.AddScoped<TutorGrpcClient>();

var app = builder.Build();

if (!app.Environment.IsDevelopment())
{
    app.UseExceptionHandler("/Error", createScopeForErrors: true);
}

app.UseStaticFiles();
app.UseAuthentication();
app.UseAuthorization();
app.UseAntiforgery();

app.MapPost("/auth/login-submit", async (HttpContext ctx, BackendApiClient api) =>
{
    var form = await ctx.Request.ReadFormAsync();
    var email = form["email"].ToString().Trim();
    var password = form["password"].ToString();

    var (auth, error) = await api.LoginAsync(email, password, ctx.RequestAborted);
    if (auth is null)
    {
        return Results.Redirect($"/login?error={Uri.EscapeDataString(error ?? "Login failed")}");
    }

    var claims = new List<Claim>
    {
        new(ClaimTypes.NameIdentifier, auth.User.Id),
        new(ClaimTypes.Name, auth.User.DisplayName),
        new(ClaimTypes.Email, auth.User.Email),
        new("cefr_level", auth.User.CefrLevel),
        new("access_token", auth.AccessToken),
    };
    var principal = new ClaimsPrincipal(new ClaimsIdentity(claims, CookieAuthenticationDefaults.AuthenticationScheme));
    await ctx.SignInAsync(CookieAuthenticationDefaults.AuthenticationScheme, principal);
    return Results.Redirect("/");
}).DisableAntiforgery();

app.MapPost("/auth/register-submit", async (HttpContext ctx, BackendApiClient api) =>
{
    var form = await ctx.Request.ReadFormAsync();
    var email = form["email"].ToString().Trim();
    var password = form["password"].ToString();
    var displayName = form["displayName"].ToString().Trim();
    var cefrLevel = form["cefrLevel"].ToString().Trim();
    if (string.IsNullOrWhiteSpace(cefrLevel))
    {
        cefrLevel = "A2";
    }

    var (auth, error) = await api.RegisterAsync(email, password, displayName, cefrLevel, ctx.RequestAborted);
    if (auth is null)
    {
        return Results.Redirect($"/register?error={Uri.EscapeDataString(error ?? "Registration failed")}");
    }

    var claims = new List<Claim>
    {
        new(ClaimTypes.NameIdentifier, auth.User.Id),
        new(ClaimTypes.Name, auth.User.DisplayName),
        new(ClaimTypes.Email, auth.User.Email),
        new("cefr_level", auth.User.CefrLevel),
        new("access_token", auth.AccessToken),
    };
    var principal = new ClaimsPrincipal(new ClaimsIdentity(claims, CookieAuthenticationDefaults.AuthenticationScheme));
    await ctx.SignInAsync(CookieAuthenticationDefaults.AuthenticationScheme, principal);
    return Results.Redirect("/");
}).DisableAntiforgery();

app.MapPost("/auth/logout-submit", async (HttpContext ctx, BackendApiClient api) =>
{
    var token = ctx.User.FindFirst("access_token")?.Value ?? string.Empty;
    await api.LogoutAsync(token, ctx.RequestAborted);
    await ctx.SignOutAsync(CookieAuthenticationDefaults.AuthenticationScheme);
    return Results.Redirect("/login");
}).DisableAntiforgery();

app.MapGet("/media/{audioKey}", async (string audioKey, BackendApiClient api, CancellationToken ct) =>
{
    var bytes = await api.GetMediaBytesAsync(audioKey, ct);
    if (bytes is null)
    {
        return Results.NotFound();
    }
    return Results.File(bytes, "audio/wav");
}).RequireAuthorization();

app.MapRazorComponents<App>()
    .AddInteractiveServerRenderMode();

app.Run();
