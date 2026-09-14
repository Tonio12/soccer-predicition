import { useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';

import { color, editorial, fontFamily, type } from '@/src/theme/tokens';

import { Text } from './Text';

const teamBadges: Record<string, { initials: string; color: string }> = {
  Arsenal: { initials: 'ARS', color: editorial.teamRed },
  Chelsea: { initials: 'CHE', color: editorial.teamBlue },
  Liverpool: { initials: 'LIV', color: editorial.teamRed },
  Brighton: { initials: 'BHA', color: editorial.teamSky },
  'Brighton & Hove Albion': { initials: 'BHA', color: editorial.teamSky },
  Inter: { initials: 'INT', color: editorial.teamNavy },
  Napoli: { initials: 'NAP', color: editorial.teamSky },
};
function initials(name: string): string {
  return teamBadges[name]?.initials ?? name.split(/\s+/).map((part) => part[0]).join('').slice(0, 3).toUpperCase();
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
          backgroundColor: showImage ? color.bg.surface : teamBadges[name]?.color ?? color.bg.elevated,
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
            color: teamBadges[name] ? color.accent.onPrimary : color.text.primary,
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
