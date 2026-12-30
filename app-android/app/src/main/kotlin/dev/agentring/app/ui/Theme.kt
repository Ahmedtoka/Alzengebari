package dev.agentring.app.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDirection
import dev.agentring.app.R
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// Alzengebari palette: deep sea green, dhow brass and coral stone. Dynamic color is off on purpose: the brand stays recognisable.
private val Light = lightColorScheme(
    primary = Color(0xFF0A4F4A),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFDCEAE6),
    onPrimaryContainer = Color(0xFF053B37),
    secondary = Color(0xFF4C6562),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFE1EAE7),
    onSecondaryContainer = Color(0xFF0D2B29),
    tertiary = Color(0xFF7A4E00),
    background = Color(0xFFEDF2F0),
    onBackground = Color(0xFF0D2B29),
    surface = Color(0xFFEDF2F0),
    onSurface = Color(0xFF0D2B29),
    surfaceVariant = Color(0xFFE1EAE7),
    onSurfaceVariant = Color(0xFF4C6562),
    surfaceContainerLowest = Color.White,
    surfaceContainerLow = Color(0xFFFFFFFF),
    surfaceContainer = Color(0xFFFFFFFF),
    surfaceContainerHigh = Color(0xFFE6EEEB),
    surfaceContainerHighest = Color(0xFFE1EAE7),
    outline = Color(0xFFA9BDB8),
    outlineVariant = Color(0xFFCBD8D4),
    error = Color(0xFFB42318),
    onError = Color.White,
    errorContainer = Color(0xFFFBE4E1),
    onErrorContainer = Color(0xFF7A1A12),
)

private val Dark = darkColorScheme(
    primary = Color(0xFF7FD0C4),
    onPrimary = Color(0xFF00302C),
    primaryContainer = Color(0xFF14504B),
    onPrimaryContainer = Color(0xFFBDEEE7),
    secondary = Color(0xFF9DB5B0),
    onSecondary = Color(0xFF15161A),
    secondaryContainer = Color(0xFF184642),
    onSecondaryContainer = Color(0xFFE4EFEC),
    tertiary = Color(0xFFF0BE62),
    background = Color(0xFF082422),
    onBackground = Color(0xFFE4EFEC),
    surface = Color(0xFF082422),
    onSurface = Color(0xFFE4EFEC),
    surfaceVariant = Color(0xFF143F3B),
    onSurfaceVariant = Color(0xFF9DB5B0),
    surfaceContainerLowest = Color(0xFF061D1B),
    surfaceContainerLow = Color(0xFF0B2B28),
    surfaceContainer = Color(0xFF0E322F),
    surfaceContainerHigh = Color(0xFF143F3B),
    surfaceContainerHighest = Color(0xFF184642),
    outline = Color(0xFF2F615C),
    outlineVariant = Color(0xFF1F4A46),
    error = Color(0xFFFF8A80),
    onError = Color(0xFF3B0A06),
    errorContainer = Color(0xFF3A1512),
    onErrorContainer = Color(0xFFFFDAD5),
)

/** Status colours that Material's scheme has no slot for. */
@Immutable
data class StatusColors(val ok: Color, val warn: Color, val bad: Color, val idle: Color)

private val LightStatus = StatusColors(ok = Color(0xFF0B7A4B), warn = Color(0xFFB7791F), bad = Color(0xFFB42318), idle = Color(0xFF8A8C94))
private val DarkStatus = StatusColors(ok = Color(0xFF43D68F), warn = Color(0xFFF0B44C), bad = Color(0xFFFF8A80), idle = Color(0xFF6A6C75))

val LocalStatusColors = staticCompositionLocalOf { LightStatus }

@OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)
private val Alexandria = FontFamily(
    listOf(400, 500, 600, 700).map {
        Font(R.font.alexandria, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it)))
    },
)

private fun Typography.inAlexandria() = copy(
    displayLarge = displayLarge.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), displayMedium = displayMedium.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    displaySmall = displaySmall.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), headlineLarge = headlineLarge.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    headlineMedium = headlineMedium.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), headlineSmall = headlineSmall.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    titleLarge = titleLarge.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), titleMedium = titleMedium.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    titleSmall = titleSmall.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), bodyLarge = bodyLarge.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    bodyMedium = bodyMedium.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), bodySmall = bodySmall.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    labelLarge = labelLarge.copy(fontFamily = Alexandria, textDirection = TextDirection.Content), labelMedium = labelMedium.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
    labelSmall = labelSmall.copy(fontFamily = Alexandria, textDirection = TextDirection.Content),
)

private val Type = Typography().inAlexandria().let { t ->
    t.copy(
        displaySmall = t.displaySmall.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp),
        headlineLarge = t.headlineLarge.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.5).sp),
        headlineMedium = t.headlineMedium.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.25).sp),
        headlineSmall = t.headlineSmall.copy(fontWeight = FontWeight.SemiBold),
        titleLarge = t.titleLarge.copy(fontWeight = FontWeight.SemiBold),
        titleMedium = t.titleMedium.copy(fontWeight = FontWeight.SemiBold),
        labelLarge = t.labelLarge.copy(fontWeight = FontWeight.SemiBold, letterSpacing = 0.sp),
        bodyLarge = t.bodyLarge.copy(lineHeight = 26.sp),
    )
}

private val AppShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(32.dp),
)

val MonoStyle = TextStyle(fontFamily = FontFamily.Monospace, fontSize = 13.sp, lineHeight = 20.sp)

@Composable
fun AgentringTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    CompositionLocalProvider(LocalStatusColors provides if (dark) DarkStatus else LightStatus,
        // The interface is in English whatever the phone's language; each text still follows its own direction.
        LocalLayoutDirection provides LayoutDirection.Ltr,
    ) {
        MaterialTheme(colorScheme = if (dark) Dark else Light, typography = Type, shapes = AppShapes, content = content)
    }
}
