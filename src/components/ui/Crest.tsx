import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';

import { color, editorial, fontFamily, type } from '@/src/theme/tokens';

import { Text } from './Text';

const SKIP = new Set(['CF', 'FC', 'CD', 'UD', 'RCD', 'DE', 'DEL', 'LA', 'EL', 'THE', 'AND']);

const teamBadges: Record<string, { initials: string; color: string }> = {
  Arsenal: { initials: 'ARS', color: editorial.teamRed },
  Chelsea: { initials: 'CHE', color: editorial.teamBlue },
  Liverpool: { initials: 'LIV', color: editorial.teamRed },
  Brighton: { initials: 'BHA', color: editorial.teamSky },
  'Brighton & Hove Albion': { initials: 'BHA', color: editorial.teamSky },
  Inter: { initials: 'INT', color: editorial.teamNavy },
  Napoli: { initials: 'NAP', color: editorial.teamSky },
  Alavés: { initials: 'ALA', color: editorial.teamBlue },
  'Deportivo Alavés': { initials: 'ALA', color: editorial.teamBlue },
  Valencia: { initials: 'VAL', color: editorial.teamRed },
  'Valencia CF': { initials: 'VAL', color: editorial.teamRed },
  Elche: { initials: 'ELC', color: editorial.teamNavy },
  'Elche CF': { initials: 'ELC', color: editorial.teamNavy },
  'Real Madrid': { initials: 'RMA', color: editorial.teamNavy },
  'Real Madrid CF': { initials: 'RMA', color: editorial.teamNavy },
  Rayo: { initials: 'RAY', color: editorial.teamRed },
  'Rayo Vallecano': { initials: 'RAY', color: editorial.teamRed },
  'Rayo Vallecano de Madrid': { initials: 'RAY', color: editorial.teamRed },
  Espanyol: { initials: 'ESP', color: editorial.teamBlue },
  'RCD Espanyol': { initials: 'ESP', color: editorial.teamBlue },
  'RCD Espanyol de Barcelona': { initials: 'ESP', color: editorial.teamBlue },
  'Premier League': { initials: 'PL', color: editorial.teamNavy },
  'La Liga': { initials: 'LL', color: editorial.teamRed },
  'Primera Division': { initials: 'LL', color: editorial.teamRed },
  'Serie A': { initials: 'SA', color: editorial.teamNavy },
  'Bundesliga': { initials: 'BL', color: editorial.teamRed },
  Championship: { initials: 'CHA', color: editorial.teamSky },
  Eredivisie: { initials: 'ERE', color: editorial.teamRed },
  'Primeira Liga': { initials: 'PPL', color: editorial.teamNavy },
};

function badgeFor(name: string) {
  if (teamBadges[name]) return teamBadges[name];
  const lower = name.toLowerCase();
  const match = Object.entries(teamBadges).find(([key]) => lower.includes(key.toLowerCase()));
  return match?.[1];
}

function initials(name: string): string {
  const badge = badgeFor(name);
  if (badge) return badge.initials;
  const parts = name
    .split(/\s+/)
    .filter((part) => !SKIP.has(part.replace(/\./g, '').toUpperCase()));
  const word = parts[parts.length - 1] ?? name;
  return word.replace(/[^A-Za-z]/g, '').slice(0, 3).toUpperCase() || name.slice(0, 3).toUpperCase();
}

type CrestProps = {
  name: string;
  uri?: string;
  size: number;
};

export function Crest({ name, uri, size }: CrestProps) {
  const [failed, setFailed] = useState(false);
  const showImage = Boolean(uri) && !failed;

  return (
    <View
      accessibilityLabel={`${name} crest`}
      style={[
        styles.shield,
        {
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: showImage ? color.bg.surface : badgeFor(name)?.color ?? color.bg.elevated,
        },
      ]}>
      {showImage ? (
        <Image
          source={{ uri }}
          onError={() => setFailed(true)}
          style={{ width: size, height: size, borderRadius: size / 2 }}
        />
      ) : (
        <Text
          variant="caption"
          style={{
            fontFamily: fontFamily.semibold,
            color: badgeFor(name) ? color.accent.onPrimary : color.text.primary,
            fontSize: Math.max(10, size / 2.6),
            lineHeight: type.caption.lineHeight,
          }}>
          {initials(name)}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  shield: {
    alignItems: 'center',
    backgroundColor: color.bg.elevated,
    borderColor: color.border.subtle,
    borderWidth: 1,
    justifyContent: 'center',
    overflow: 'hidden',
  },
});
