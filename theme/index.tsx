import React from 'react';
import {
  Layout as DefaultLayout,
  HomeLayout,
  NotFoundLayout,
  setup,
} from 'rspress/theme';
import ImageLightbox from './components/ImageLightbox';

export const Layout: React.FC<React.ComponentProps<typeof DefaultLayout>> = (props) => {
  return (
    <>
      <DefaultLayout {...props} />
      <ImageLightbox />
    </>
  );
};

export * from 'rspress/theme';

export default {
  Layout,
  get HomeLayout() {
    return HomeLayout;
  },
  get NotFoundLayout() {
    return NotFoundLayout;
  },
  get setup() {
    return setup;
  },
};
